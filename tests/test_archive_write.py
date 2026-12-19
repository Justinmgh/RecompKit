import ctypes
import pathlib
import struct
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
def object_file(symbols, platform=2, bad_offset=False):
    """Minimal synthetic Mach-O symbol-table fixture, not a linkable program."""
    names=bytearray(b'\0')
    entries=bytearray()
    for name,kind,value in symbols:
        offset=len(names)
        names+=name.encode()+b'\0'
        entries+=struct.pack('<IBBHQ',offset,kind,1,0,value)
    symoff=32+48
    stroff=symoff+len(entries)
    platform_command=struct.pack('<6I',0x32,24,platform,0x100000,0x120200,0)
    symtab=struct.pack('<6I',2,24,0xffffffff if bad_offset else symoff,len(symbols),stroff,len(names))
    return struct.pack('<8I',0xfeedfacf,0x100000c,0,1,2,48,0,0)+platform_command+symtab+entries+names

def parse_archive(data):
    assert data[:8]==b'!<arch>\n'
    entries={}
    offset=8
    while offset<len(data):
        assert offset%8==0
        head=data[offset:offset+60]
        assert head[58:]==b'`\n'
        size=int(head[48:58])
        name_size=int(head[:16].strip()[3:])
        start=offset+60
        name=data[start:start+name_size].rstrip(b'\0').decode()
        entries[offset]=(name,data[start+name_size:start+size])
        offset=start+size+(size&1)
    assert offset==len(data)
    return entries

class ArchiveWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.temp.name)/'libtest.so'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC','-I'+str(ROOT/'src'),str(ROOT/'src/rk_archive_write.c'),str(ROOT/'src/rk_archive.c'),'-o',str(path)],check=True)
        cls.lib=ctypes.CDLL(str(path))
        cls.write=cls.lib.rk_archive_write
        cls.write.argtypes=[ctypes.c_char_p,ctypes.POINTER(ctypes.c_char_p),ctypes.c_size_t]
        cls.write.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
        self.out=self.root/'output.a'
    def tearDown(self):
        self.temp.cleanup()
    def build(self,objects,output=None):
        paths=[]
        for i,data in enumerate(objects):
            p=self.root/f'{i}.o';p.write_bytes(data);paths.append(str(p).encode())
        arr=(ctypes.c_char_p*len(paths))(*paths)
        return self.write(str(output or self.out).encode(),arr,len(paths))
    def test_index_offsets_and_exported_symbols(self):
        first=object_file([('_first',0x0f,0),('_undefined',0x01,0),('_local',0x0e,0),('_common',0x01,4)])
        second=object_file([('_second',0x0f,0),('_absolute',0x03,123)])
        self.assertEqual(self.build([first,second]),0)
        members=parse_archive(self.out.read_bytes())
        name,table=members.pop(8);self.assertEqual(name,'__.SYMDEF')
        ranlib_bytes=struct.unpack_from('<I',table)[0]
        self.assertEqual(ranlib_bytes,32)
        string_length=struct.unpack_from('<I',table,4+ranlib_bytes)[0]
        strings=table[8+ranlib_bytes:8+ranlib_bytes+string_length]
        actual={}
        for i in range(4,4+ranlib_bytes,8):
            symbol_offset,member_offset=struct.unpack_from('<II',table,i)
            symbol=strings[symbol_offset:].split(b'\0',1)[0].decode()
            actual[symbol]=members[member_offset][0]
        self.assertEqual(actual,{'_first':'member-0000.o','_common':'member-0000.o','_second':'member-0001.o','_absolute':'member-0001.o'})
        self.assertEqual(members[next(iter(members))][1][:len(first)],first)
        self.assertEqual(len(members),2)
    def test_deterministic(self):
        objects=[object_file([('_x',0x0f,0)])]
        self.assertEqual(self.build(objects),0)
        other=self.root/'other.a';self.assertEqual(self.build(objects,other),0)
        self.assertEqual(self.out.read_bytes(),other.read_bytes())
    def test_invalid_or_unterminated_symbol(self):
        valid=object_file([('_x',0x0f,0)])
        for data in (b'bad',object_file([('_x',0x0f,0)],platform=7),object_file([('_x',0x0f,0)],bad_offset=True),valid[:-1]+b'X',valid[:-1]):
            with self.subTest(data=data):
                self.assertNotEqual(self.build([data]),0)
                self.assertFalse(self.out.exists())
    def test_nonindexed_symbol_names_are_validated(self):
        for kind in (0x0e,0x01,0xe0):
            valid=object_file([('_export',0x0f,0),('_other',kind,0)])
            for corrupt in ('offset','unterminated'):
                bad=bytearray(valid)
                if corrupt=='offset':
                    struct.pack_into('<I',bad,96,0xffffffff)
                else:
                    bad[-1]=88
                with self.subTest(kind=kind,corrupt=corrupt):
                    self.assertNotEqual(self.build([bad]),0)
                    self.assertFalse(self.out.exists())
    def test_unnamed_local_and_debug_symbols(self):
        data=bytearray(object_file([('_export',0x0f,0),('_local',0x0e,0),('_debug',0xe0,0)]))
        struct.pack_into('<I',data,96,0)
        struct.pack_into('<I',data,112,0)
        self.assertEqual(self.build([data]),0)
    def test_valid_indirect_alias(self):
        data=object_file([('_alias',0x0b,8),('_target',0x0f,0)])
        self.assertEqual(self.build([data]),0)
        _,table=parse_archive(self.out.read_bytes())[8]
        self.assertEqual(struct.unpack_from('<I',table)[0],16)
        self.assertIn(b'_alias\0',table)
    def test_invalid_indirect_alias_target(self):
        for kind in (0x0a,0x0b):
            for value in (0,0xffffffff,0x100000008,16):
                data=object_file([('_alias',kind,value),('_target',0x0f,0)])
                if value==16:
                    # All symbol names remain valid; only the alias target is unterminated.
                    data=bytearray(data+b'trailing')
                    struct.pack_into('<I',data,76,24)
                with self.subTest(kind=kind,value=value):
                    self.assertNotEqual(self.build([data]),0)
                    self.assertFalse(self.out.exists())
    def test_symbol_free_object_without_symtab(self):
        data=struct.pack('<8I',0xfeedfacf,0x100000c,0,1,1,24,0,0)+struct.pack('<6I',0x32,24,2,0x100000,0x120200,0)
        self.assertEqual(self.build([data]),0)
        members=parse_archive(self.out.read_bytes())
        self.assertEqual(struct.unpack_from('<II',members[8][1]),(0,0))
        self.assertEqual(len(members),2)
        self.assertEqual(members[next(o for o in members if o!=8)][1][:len(data)],data)
    def test_empty_symtab_zero_offsets(self):
        data=bytearray(object_file([]))[:80]
        struct.pack_into('<4I',data,64,0,0,0,0)
        self.assertEqual(self.build([data]),0)
    def test_empty_and_existing_output(self):
        self.assertNotEqual(self.build([]),0)
        self.out.write_bytes(b'preserve')
        self.assertNotEqual(self.build([object_file([('_x',0x0f,0)])]),0)
        self.assertEqual(self.out.read_bytes(),b'preserve')
    def test_no_exported_symbols(self):
        self.assertEqual(self.build([object_file([('_undefined',1,0)])]),0)
        _,table=parse_archive(self.out.read_bytes())[8]
        self.assertEqual(struct.unpack_from('<II',table),(0,0))

if __name__=='__main__':unittest.main()
