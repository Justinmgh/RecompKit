import importlib.util,pathlib,tempfile,unittest,json,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('compdb',ROOT/'scripts/manifest-from-compdb.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        (self.root/'a.c').touch();(self.root/'b.cpp').touch();(self.root/'inc').mkdir()
        self.entries=[dict(directory=str(self.root),file=n,arguments=['clang','-c',n,'-std='+s,'-O2','-Iinc','-DVALUE=7','-o',n+'.o'])
                      for n,s in [('a.c','c17'),('b.cpp','c++20')]]
    def tearDown(self):self.temp.cleanup()
    def convert(self, **overrides):
        args=dict(root=self.root,entries=self.entries,name='Example',bundle_id='dev.test.example',frameworks=['UIKit'],libraries=[])
        args.update(overrides)
        return mod.convert(**args)
    def audit(self, **overrides):
        args=dict(root=self.root,entries=self.entries,name='Example',bundle_id='dev.test.example',frameworks=['UIKit'],libraries=[])
        args.update(overrides)
        return mod.audit(**args)
    def test_audit_collects_multiple_command_failures(self):
        self.entries[0]['arguments'].append('-fplugin=foo')
        self.entries[1]['arguments'].append('-std=invalid')
        result=self.audit()
        self.assertFalse(result['compatible']);self.assertFalse(result['project_checked'])
        self.assertEqual([x['command'] for x in result['command_blockers']],[1,2])
    def test_audit_checks_project_settings_and_exclusions(self):
        self.entries[1]['arguments'].append('-O3')
        result=self.audit()
        self.assertEqual(result['supported_commands'],2);self.assertFalse(result['compatible'])
        self.assertTrue(result['project_checked']);self.assertIn('differ',result['project_error'])
        result=self.audit(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.assertTrue(result['compatible'])
        result=self.audit(exclude=['*.cpp']);self.assertTrue(result['compatible']);self.assertEqual(result['excluded_commands'],1)
    def test_audit_malformed_command_and_cli(self):
        self.entries.append(None)
        db=self.root/'compile_commands.json';db.write_text(json.dumps(self.entries))
        result=subprocess.run([sys.executable,str(ROOT/'scripts/manifest-from-compdb.py'),str(self.root),str(db),'--name','Example','--bundle-id','dev.test.example','--audit'],capture_output=True)
        self.assertEqual(result.returncode,2,result.stderr)
        data=json.loads(result.stdout);self.assertEqual(data['supported_commands'],2)
        self.assertIsNone(data['command_blockers'][0]['file']);self.assertFalse(data['compatible'])

    def test_resources_conversion_and_audit(self):
        (self.root/'Assets').mkdir();(self.root/'config.txt').write_text('ok')
        result=self.convert(resources=['Assets','config.txt'])
        self.assertEqual(result['schema'],2);self.assertEqual(result['resources'],['Assets','config.txt'])
        self.assertTrue(self.audit(resources=['Assets'])['compatible'])
        for bad in ('../config.txt','missing','./config.txt','Info.plist'):
            with self.subTest(path=bad), self.assertRaises((ValueError,OSError)):
                self.convert(resources=[bad])
        with self.assertRaises(ValueError):self.convert(resources=['Assets','Assets'])
        self.assertFalse(self.audit(resources=['missing'])['compatible'])
        (self.root/'Frameworks').mkdir()
        with self.assertRaisesRegex(ValueError,'reserved resource name'):self.convert(resources=['Frameworks'])
    def test_build11_compile_and_link_settings(self):
        (self.root/'inc'/'config.h').write_text('#define RK_CONFIG 2')
        for entry in self.entries:
            entry['arguments'] += ['-include','inc/config.h','-ffp-contract=off']
        data=self.convert(system_libraries=['z','sqlite3'])
        self.assertEqual(data['schema'],2)
        self.assertEqual(data['forced_includes'],['inc/config.h'])
        self.assertEqual(data['fp_contract'],'off')
        self.assertEqual(data['system_libraries'],['z','sqlite3'])
        self.assertTrue(self.audit(system_libraries=['z'])['compatible'])

    def test_build11_target_compile_settings(self):
        (self.root/'shared.h').touch()
        (self.root/'extra.h').touch()
        for entry in self.entries:entry['arguments'] += ['-include','shared.h']
        self.entries[1]['arguments'] += ['-include','extra.h','-ffp-contract=fast']
        data=self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.assertEqual(data['forced_includes'],['shared.h'])
        self.assertNotIn('fp_contract',data)
        target=data['library_targets'][0]
        self.assertEqual(target['forced_includes'],['extra.h'])
        self.assertEqual(target['fp_contract'],'fast')
        self.entries[0]['arguments'] += ['-ffp-contract=off']
        self.entries[1]['arguments'].pop()
        data=self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.assertEqual(data['library_targets'][0]['fp_contract'],'default')
        self.entries[1]['arguments'].remove('shared.h')
        self.entries[1]['arguments'].remove('-include')
        with self.assertRaisesRegex(ValueError,'forced includes must start'):
            self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)

    def test_build11_reject_invalid_settings(self):
        for libs in (['z','z'],['-lfoo'],['../z'],['unknown']):
            with self.subTest(libs=libs),self.assertRaises(ValueError):
                self.convert(system_libraries=libs)
        self.entries[0]['arguments'] += ['-ffp-contract=unsafe']
        self.assertFalse(self.audit()['compatible'])
        self.entries[0]['arguments'].pop()
        (self.root/'real.h').touch()
        (self.root/'link.h').symlink_to('real.h')
        for path in ('missing.h','link.h'):
            self.entries[0]['arguments'] += ['-include',path]
            self.assertFalse(self.audit()['compatible'])
            del self.entries[0]['arguments'][-2:]

    def test_build11_language_standards_and_system_headers(self):
        (self.root/'sys').mkdir()
        self.entries[0]['arguments'][3]='-std=gnu11'
        self.entries[1]['arguments'][3]='-std=c++17'
        for entry in self.entries:entry['arguments'] += ['-isystem','sys','-fvisibility=hidden']
        d=self.convert()
        self.assertEqual(d['schema'],2)
        self.assertEqual(d['language_standards'],{'c':'gnu11','c++':'c++17'})
        self.assertEqual(d['system_include_dirs'],['sys'])
        self.assertEqual(d['include_dirs'],['inc'])
        self.assertEqual(d['visibility'],'hidden')
        self.assertTrue(self.audit()['compatible'])

    def test_build11_target_language_override_and_visibility(self):
        (self.root/'other.cpp').touch()
        other=dict(self.entries[1],file='other.cpp',arguments=self.entries[1]['arguments'][:])
        other['arguments'][2]='other.cpp'
        self.entries.append(other)
        self.entries[1]['arguments'][3]='-std=gnu++17'
        self.entries[1]['arguments']+=['-fvisibility=hidden']
        self.entries[0]['arguments']+=['-fvisibility=hidden']
        (self.root/'sys').mkdir()
        other['arguments']+=['-isystem','sys']
        with self.assertRaises(ValueError):self.convert()
        d=self.convert(library_targets=['Other=other.cpp'],per_target_settings=True)
        self.assertEqual(d['language_standards'],{'c++':'gnu++17'})
        target=d['library_targets'][0]
        self.assertEqual(target['language_standards'],{'c++':'default'})
        self.assertEqual(target['visibility'],'default')
        self.assertEqual(target['system_include_dirs'],['sys'])
        # Same-language divergence alone cannot be silently merged.
        for e in self.entries[:2]: e['arguments'].remove('-fvisibility=hidden')
        other['arguments']=other['arguments'][:-2]
        with self.assertRaisesRegex(ValueError,'language standards differ'):self.convert()

    def test_archive_dependencies_order_and_audit(self):
        for name in ('base.a','middle.a','client.a','unrelated.a'):(self.root/name).touch()
        opts=dict(libraries=['base.a','middle.a','client.a','unrelated.a'],
                  archive_deps=['client.a=middle.a','middle.a=base.a'])
        self.assertEqual(self.convert(**opts)['static_libraries'],['client.a','middle.a','base.a','unrelated.a'])
        self.assertTrue(self.audit(**opts)['compatible'])
        for bad in (['client.a=unknown.a'],['base.a=base.a'],['base.a=client.a','client.a=base.a']):
            opts['archive_deps']=bad
            self.assertFalse(self.audit(**opts)['compatible'])
        with self.assertRaises(ValueError):self.convert(libraries=['base.a','base.a'],archive_deps=['base.a=base.a'])
        # Explicit repeat ordering remains possible without dependency sorting.
        self.assertEqual(self.convert(libraries=['base.a','base.a'])['static_libraries'],['base.a','base.a'])

    def test_build11_reject_invalid_new_options(self):
        for flag in ('-fvisibility=protected','-fvisibility=arbitrary','-std=c++17'):
            old=self.entries[0]['arguments'][:]
            self.entries[0]['arguments'].append(flag)
            with self.subTest(flag=flag),self.assertRaises(ValueError):self.convert()
            self.entries[0]['arguments']=old
        (self.root/'syslink').symlink_to('inc',target_is_directory=True)
        self.entries[0]['arguments']+=['-isystem','syslink']
        self.assertFalse(self.audit()['compatible'])

    def test_supported(self):
        d=self.convert();self.assertEqual(d['sources'],['a.c','b.cpp']);self.assertEqual(d['defines'],{'VALUE':'7'});self.assertEqual(d['include_dirs'],['inc'])
    def test_reject_raw_flag(self):
        self.entries[0]['arguments'].append('-fplugin=foo')
        with self.assertRaises(ValueError):self.convert()
    def test_reject_divergent_options(self):
        self.entries[1]['arguments'].append('-O3')
        with self.assertRaises(ValueError):self.convert()
    def test_reject_wrong_standard(self):
        self.entries[1]['arguments'][3]='-std=c17'
        with self.assertRaises(ValueError):self.convert()
    def test_reject_symlinked_source(self):
        (self.root/'alias.c').symlink_to('a.c')
        self.entries[0]['file']='alias.c'
        self.entries[0]['arguments'][2]='alias.c'
        with self.assertRaisesRegex(ValueError,'linked'):self.convert()
    def test_reject_link_in_compiler_input_only(self):
        (self.root/'alias.c').symlink_to('a.c')
        self.entries[0]['arguments'][2]='alias.c'
        with self.assertRaisesRegex(ValueError,'linked'):self.convert()
    def test_reject_linked_include_directory(self):
        (self.root/'alias').symlink_to('inc',target_is_directory=True)
        for e in self.entries:e['arguments'][5]='-Ialias'
        with self.assertRaisesRegex(ValueError,'linked'):self.convert()
    def test_reject_linked_parent_before_dotdot(self):
        (self.root/'alias').symlink_to('inc',target_is_directory=True)
        self.entries[0]['file']='alias/../a.c'
        self.entries[0]['arguments'][2]='alias/../a.c'
        with self.assertRaisesRegex(ValueError,'linked'):self.convert()
    def test_reject_linked_working_directory(self):
        (self.root/'alias').symlink_to('inc',target_is_directory=True)
        self.entries[0]['directory']=str(self.root/'alias')
        self.entries[0]['file']='../a.c'
        self.entries[0]['arguments'][2]='../a.c'
        with self.assertRaisesRegex(ValueError,'linked'):self.convert()
    def test_reject_linked_archive(self):
        (self.root/'real.a').touch()
        (self.root/'alias.a').symlink_to('real.a')
        with self.assertRaisesRegex(ValueError,'linked'):self.convert(libraries=['alias.a'])
    def test_accept_nonlinked_parent_traversal(self):
        for e in self.entries:
            e['directory']=str(self.root/'inc')
            e['file']='../'+e['file']
            e['arguments'][2]=e['file']
            e['arguments'][5]='-I../inc'
        self.assertEqual(self.convert()['sources'],['a.c','b.cpp'])
    def test_reserved_and_long_bundle_ids(self):
        for bundle in ('dev.recompkit.builder','DEV.RECOMPKIT.LOCALTEST','dev.'+'x'*125):
            with self.subTest(bundle=bundle),self.assertRaises(ValueError):self.convert(bundle_id=bundle)
    def test_framework_and_archive_limits(self):
        self.assertEqual(len(self.convert(frameworks=['UIKit']*32)['frameworks']),32)
        with self.assertRaises(ValueError):self.convert(frameworks=['UIKit']*33)
        (self.root/'lib.a').touch()
        self.assertEqual(len(self.convert(libraries=['lib.a']*128)['static_libraries']),128)
        self.assertEqual(self.convert(libraries=['lib.a']*128)['schema'],1)
        for n in (129,162,256):
            result=self.convert(libraries=['lib.a']*n)
            self.assertEqual(result['schema'],2)
            self.assertEqual(len(result['static_libraries']),n)
        with self.assertRaises(ValueError):self.convert(libraries=['lib.a']*257)
    def test_macro_lengths_and_control_characters(self):
        for flag in ('-D'+'X'*129+'=1','-DX='+'x'*1025,'-DX='+'\U0001f600'*513,'-DX=bad\nvalue','-DX=bad\u200dvalue'):
            with self.subTest(flag=flag):
                for e in self.entries:e['arguments'][6]=flag
                with self.assertRaises(ValueError):self.convert()
        for e in self.entries:e['arguments'][6]='-DX='+'\U0001f600'*512
        self.assertEqual(self.convert()['defines']['X'],'\U0001f600'*512)
    def test_include_and_macro_count_limits(self):
        for e in self.entries:e['arguments'].extend(['-Iinc']*127)
        self.assertEqual(len(self.convert()['include_dirs']),128)
        for e in self.entries:e['arguments'].append('-Iinc')
        with self.assertRaises(ValueError):self.convert()
        for e in self.entries:
            del e['arguments'][-128:]
            e['arguments'].extend(f'-DM{i}=1' for i in range(127))
        self.assertEqual(len(self.convert()['defines']),128)
        for e in self.entries:e['arguments'].append('-DOVER=1')
        with self.assertRaises(ValueError):self.convert()
    def test_long_path_limit(self):
        parent=self.root
        for part in ('x'*200,'y'*200,'z'*110):
            parent=parent/part;parent.mkdir()
        (parent/'a.c').touch()
        source=(parent/'a.c').relative_to(self.root).as_posix()
        self.entries[0]['file']=source
        self.entries[0]['arguments'][2]=source
        with self.assertRaisesRegex(ValueError,'invalid project path'):self.convert()
    def test_serialized_size_limit(self):
        # Individually valid fields: 128 macros plus long Unicode source paths.
        parent=self.root
        for i in range(5):
            parent=parent/('界'*50+str(i));parent.mkdir()
        entries=[]
        macros=['-DM'+str(i)+'='+'é'*1024 for i in range(128)]
        for i in range(200):
            name=(parent/f'{i}.c').relative_to(self.root).as_posix()
            (self.root/name).touch()
            entries.append(dict(directory=str(self.root),file=name,arguments=['clang','-c',name,'-std=c17',*macros]))
        with self.assertRaisesRegex(ValueError,'manifest exceeds 1 MiB'):self.convert(entries=entries)
    def test_cli_writes_no_manifest_on_rejection(self):
        db=self.root/'compile_commands.json';db.write_text(json.dumps(self.entries))
        result=subprocess.run([sys.executable,str(ROOT/'scripts/manifest-from-compdb.py'),str(self.root),str(db),'--name','Example','--bundle-id','dev.recompkit.builder'],capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertEqual(result.stdout,b'')
        self.assertIn(b'reserved',result.stderr)
    def test_cmake_style_flags(self):
        (self.root/'sys').mkdir()
        for e in self.entries:
            e['arguments']=[e['arguments'][0],'-isystem',str(self.root/'sys'),'-Iinc','-DNDEBUG','-g','-Wall','-Wno-unused-parameter','-pipe','-fPIC','-mios-version-min=16.0','-MD','-MT','x','-MF','x.d',*e['arguments'][1:]]
            e['arguments'][0]='/usr/bin/clang-22'
        notes=[];d=self.convert(notes=notes)
        self.assertEqual(d['include_dirs'],['inc','inc']);self.assertEqual(d['defines']['NDEBUG'],'1')
        self.assertEqual(d['system_include_dirs'],['sys']);self.assertEqual(d['schema'],2)
        self.assertEqual(notes,[])
    def test_reject_unknown_standard_response_and_warning_forms(self):
        for flag in ('-std=invalid','@rsp','-Wl,-x','-Xclang','-W','-w1'):
            with self.subTest(flag=flag):
                entry=self.entries[0];original=entry['arguments'][:]
                try:
                    if flag=='-std=invalid':entry['arguments'][3]=flag
                    else:entry['arguments'].append(flag)
                    with self.assertRaises(ValueError):self.convert()
                finally:entry['arguments']=original
    def test_response_files(self):
        (self.root/'flags.rsp').write_text('-Iinc "-DNAME=a b"\n')
        for e in self.entries:e['arguments'].append('@flags.rsp')
        d=self.convert()
        self.assertEqual(d['defines'],{'VALUE':'7','NAME':'a b'})
        self.assertEqual(d['include_dirs'],['inc','inc'])
        self.assertTrue(self.audit()['compatible'])
    def test_response_flags_on_one_target_only(self):
        (self.root/'flags.rsp').write_text('-DONLY_A=1 -O3')
        self.entries[0]['arguments'].append('@flags.rsp')
        with self.assertRaisesRegex(ValueError,'per-file'):self.convert()
        opts=dict(library_targets=['A=a.c'],per_target_settings=True)
        d=self.convert(**opts)
        self.assertEqual(d['sources'],['b.cpp'])
        self.assertEqual(d['defines'],{'VALUE':'7'})
        self.assertEqual(d['optimization'],'2')
        self.assertEqual(d['library_targets'],[dict(name='A',sources=['a.c'],optimization='3',defines={'ONLY_A':'1'})])
        self.assertTrue(self.audit(**opts)['compatible'])
    def test_response_missing_cli_and_audit(self):
        self.entries[0]['arguments'].append('@rsp')
        with self.assertRaisesRegex(ValueError,'cannot read response file @rsp'):self.convert()
        audit=self.audit()
        self.assertEqual(audit['supported_commands'],1)
        self.assertEqual(audit['command_blockers'][0]['file'],'a.c')
        self.assertIn('response file @rsp',audit['command_blockers'][0]['error'])
        db=self.root/'compile_commands.json';db.write_text(json.dumps(self.entries))
        r=subprocess.run([sys.executable,str(ROOT/'scripts/manifest-from-compdb.py'),str(self.root),str(db),'--name','Example','--bundle-id','dev.test.example'],capture_output=True)
        self.assertEqual(r.returncode,2)
        self.assertEqual(r.stdout,b'')
        self.assertIn(b'response file @rsp',r.stderr)
        self.assertNotIn(b'Traceback',r.stderr)
    def test_invalid_response_files(self):
        (self.root/'flags.rsp').write_text('-DX=1')
        (self.root/'n.rsp').write_text('@flags.rsp')
        (self.root/'big.rsp').write_bytes(b' '*((1<<20)+1))
        (self.root/'many.rsp').write_text('-Wall '*4096)
        (self.root/'quote.rsp').write_text('"')
        (self.root/'encoding.rsp').write_bytes(b'\xff')
        (self.root/'dir.rsp').mkdir()
        (self.root/'link.rsp').symlink_to('flags.rsp')
        (self.root/'alias').symlink_to('inc',target_is_directory=True)
        with tempfile.TemporaryDirectory() as external:
            outside=pathlib.Path(external)/'out.rsp';outside.write_text('-DX=1')
            (self.root/'external.rsp').symlink_to(outside)
            for name,reason in (
                (str(outside),'invalid response file'),('n.rsp','nested'),
                ('big.rsp','larger than 1 MiB'),('many.rsp','4096 arguments'),
                ('quote.rsp','unreadable'),('encoding.rsp','unreadable'),
                ('dir.rsp','not a supported'),('link.rsp','linked project path'),
                ('alias/../flags.rsp','linked project path'),('external.rsp','linked project path'),
                ('','empty response file path')):
                with self.subTest(name=name):
                    self.entries[0]['arguments'].append('@'+name)
                    try:
                        with self.assertRaisesRegex(ValueError,reason):self.convert()
                    finally:self.entries[0]['arguments'].pop()
    def test_response_total_argument_limit(self):
        (self.root/'flags.rsp').write_text('-Wall')
        self.entries[0]['arguments'].extend(['@flags.rsp']+['-Wall']*4096)
        with self.assertRaisesRegex(ValueError,'4096 arguments'):self.convert()
    def test_target_dependency_link_order(self):
        (self.root/'m.c').touch()
        self.entries.append(dict(directory=str(self.root),file='m.c',arguments=['clang','-c','m.c','-std=c17','-O2','-Iinc','-DVALUE=7','-o','m.o']))
        base=dict(library_targets=['Base=a.c','App=b.cpp'])
        self.assertEqual([t['name'] for t in self.convert(**base)['library_targets']],['Base','App'])
        d=self.convert(target_deps=['App=Base'],**base)
        self.assertEqual(d['sources'],['m.c'])
        self.assertEqual([t['name'] for t in d['library_targets']],['App','Base'])
        for bad in (['App=Base','Base=App'],['App=App'],['App=Missing'],['Nope=Base'],['App=']):
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.convert(target_deps=bad,**base)
        with self.assertRaises(ValueError):self.convert(target_deps=['App=Base'])
    def test_exclude_patterns(self):
        (self.root/'t.c').touch()
        d=self.convert(entries=self.entries+[dict(directory=str(self.root),file='t.c',arguments=['clang','-c','t.c','-O9'])],exclude=['t.c'])
        self.assertEqual(d['sources'],['a.c','b.cpp'])
        self.assertEqual(self.convert(exclude=['*.cpp'])['sources'],['a.c'])
        with self.assertRaisesRegex(ValueError,'no sources remain'):self.convert(exclude=['*'])
    def test_malformed_entries(self):
        for entries in ([1],[{'directory':1,'file':'a.c'}],[{'directory':str(self.root),'file':None}],{'a':1}):
            with self.subTest(entries=entries),self.assertRaises(ValueError):self.convert(entries=entries)
    def test_cli_accepts_build_directory_and_exclude(self):
        (self.root/'build').mkdir();(self.root/'build'/'compile_commands.json').write_text(json.dumps(self.entries))
        result=subprocess.run([sys.executable,str(ROOT/'scripts/manifest-from-compdb.py'),str(self.root),str(self.root/'build'),'--name','Example','--bundle-id','dev.test.example','--exclude','b.*'],capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['sources'],['a.c'])
    def test_cli_rejects_oversized_database(self):
        db=self.root/'big.json'
        with db.open('wb') as f:f.truncate(64*1024*1024+1)
        result=subprocess.run([sys.executable,str(ROOT/'scripts/manifest-from-compdb.py'),str(self.root),str(db),'--name','Example','--bundle-id','dev.test.example'],capture_output=True)
        self.assertEqual(result.returncode,2);self.assertIn(b'64 MiB',result.stderr)
    def test_ordered_library_targets(self):
        d=self.convert(library_targets=['Math=*.cpp'])
        self.assertEqual(d['sources'],['a.c'])
        self.assertEqual(d['library_targets'],[dict(name='Math',sources=['b.cpp'])])
        for specs in (['L=*','M=*.cpp'], ['L=*.missing'], ['L=*'], ['L=*.cpp','l=*.c']):
            with self.subTest(specs=specs),self.assertRaises(ValueError):self.convert(library_targets=specs)
    def test_archive_product(self):
        d=self.convert(frameworks=[],product_type='static_library')
        self.assertEqual(d['product_type'],'static_library')
        self.assertEqual(d['frameworks'],[])
        with self.assertRaises(ValueError):self.convert(product_type='static_library')
    def test_per_target_settings_schema2(self):
        self.entries[1]['arguments']=['clang','-c','b.cpp','-std=c++20','-Os','-Iinc','-Iextra','-DVALUE=8','-DONLY=1','-o','b.o']
        (self.root/'extra').mkdir()
        with self.assertRaises(ValueError):self.convert(library_targets=['Math=*.cpp'])  # v1 stays strict
        d=self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.assertEqual(d['schema'],2)
        self.assertEqual((d['optimization'],d['include_dirs'],d['defines']),('2',['inc'],{'VALUE':'7'}))
        self.assertEqual(d['library_targets'],[dict(name='Math',sources=['b.cpp'],optimization='s',include_dirs=['extra'],defines={'VALUE':'8','ONLY':'1'})])
    def test_per_target_settings_equal_stays_minimal(self):
        d=self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.assertEqual(d['library_targets'],[dict(name='Math',sources=['b.cpp'])])
    def test_per_target_settings_rejections(self):
        with self.assertRaises(ValueError):self.convert(per_target_settings=True)  # needs targets
        self.entries[1]['arguments']=['clang','-c','b.cpp','-std=c++20','-O2','-DVALUE=7','-o','b.o']  # drops -Iinc
        with self.assertRaises(ValueError):self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
        self.entries[1]['arguments']=['clang','-c','b.cpp','-std=c++20','-O2','-Iinc','-o','b.o']  # drops define
        with self.assertRaises(ValueError):self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
    def test_per_target_settings_divergence_within_group(self):
        (self.root/'c.cpp').touch()
        self.entries.append(dict(directory=str(self.root),file='c.cpp',arguments=['clang','-c','c.cpp','-std=c++20','-O0','-Iinc','-DVALUE=7','-o','c.o']))
        with self.assertRaises(ValueError):self.convert(library_targets=['Math=*.cpp'],per_target_settings=True)
if __name__=='__main__':unittest.main()
