#pragma once
#import <UIKit/UIKit.h>
#import "rk_project.h"
#include "rk_workspace_io.h"
#include "rk_selfhost_identity.h"
#include "rk_generated.h"

static void RKWorkspaceAlert(UIViewController *owner,NSString *title,NSString *message){
    UIAlertController *a=[UIAlertController alertControllerWithTitle:title message:message preferredStyle:UIAlertControllerStyleAlert];
    [a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
    [owner presentViewController:a animated:YES completion:nil];
}
static BOOL RKWorkspaceProtected(NSURL *root,NSDictionary *manifest){
    NSString *bundle=manifest[@"bundle_id"];
    return [root.lastPathComponent.lowercaseString hasPrefix:@"selfhostproject"]||
        RKSelfHostManifestIdentity(manifest)||[bundle.lowercaseString hasPrefix:@"dev.recompkit.selfhost"];
}
static NSData *RKWorkspaceRead(NSURL *root,NSString *relative){
    NSMutableData *data=[NSMutableData dataWithLength:RK_EDIT_LIMIT];size_t n=0;
    if(RKEditRead(root.fileSystemRepresentation,relative.UTF8String,data.mutableBytes,data.length,&n)!=RK_EDIT_OK)return nil;
    data.length=n;return data;
}
static NSString *RKWorkspaceSave(NSURL *root,NSString *relative,NSData *old,NSData *next){
    if(!old||!next||next.length>RK_EDIT_LIMIT)return @"Text must be UTF-8 and at most 1 MiB.";
    NSDictionary *manifest=RKLoadProjectManifest(root,NULL);
    if(RKWorkspaceProtected(root,manifest))return @"Self-host sources remain read-only to preserve update hashes.";
    if([relative caseInsensitiveCompare:@"recompkit.json"]==NSOrderedSame){
        NSString *why=nil;
        NSDictionary *candidate=RKValidateProjectManifestData(root,next,&why);
        if(!candidate)return why?:@"Invalid manifest.";
        if(RKWorkspaceProtected(root,candidate))return @"Reserved self-host identity.";
    }
    NSURL *url=RKProjectChild(root,relative,NO);
    if(!url)return @"File is missing or not a regular project file.";
    __block int rc=RK_EDIT_IO;NSError *err=nil;
    NSFileCoordinator *coordinator=[[NSFileCoordinator alloc] initWithFilePresenter:nil];
    [coordinator coordinateWritingItemAtURL:url options:NSFileCoordinatorWritingForReplacing error:&err byAccessor:^(NSURL *located){
        if(![located.path isEqual:url.path])return;
        rc=RKEditSave(root.fileSystemRepresentation,relative.UTF8String,old.bytes,old.length,next.bytes,next.length,NSUUID.UUID.UUIDString.UTF8String);
    }];
    if(err)return err.localizedDescription;
    if(rc==RK_EDIT_CONFLICT)return @"File changed externally. Your draft was not saved; reopen the file to reload it.";
    if(rc!=RK_EDIT_OK)return @"Save refused. Existing file preserved.";
    return nil;
}
@interface RKSourceEditor : UIViewController <UITextViewDelegate>
@property(nonatomic,strong) NSURL *root;
@property(nonatomic,copy) NSString *relative;
@property(nonatomic,strong) NSData *original;
@property(nonatomic,strong) UITextView *editor;
@property(nonatomic,strong) UILabel *status;
@property(nonatomic) BOOL readOnly,oldGesture;
@end
@implementation RKSourceEditor
- (void)viewDidLoad{
    [super viewDidLoad];self.view.backgroundColor=UIColor.systemBackgroundColor;self.title=self.relative.lastPathComponent;
    self.navigationItem.leftBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"Back" style:UIBarButtonItemStylePlain target:self action:@selector(goBack)];
    self.original=RKWorkspaceRead(self.root,self.relative);
    NSString *text=self.original?[[NSString alloc] initWithData:self.original encoding:NSUTF8StringEncoding]:nil;
    if(text&&[text rangeOfString:[NSString stringWithFormat:@"%C",(unichar)0]].location!=NSNotFound)text=nil;
    self.readOnly=self.readOnly||!text;
    self.editor=[UITextView new];self.editor.text=text?:@"Unsupported, binary, missing, or larger than 1 MiB.";
    self.editor.font=[UIFont monospacedSystemFontOfSize:15 weight:UIFontWeightRegular];
    self.editor.autocapitalizationType=UITextAutocapitalizationTypeNone;self.editor.autocorrectionType=UITextAutocorrectionTypeNo;
    self.editor.smartQuotesType=UITextSmartQuotesTypeNo;self.editor.smartDashesType=UITextSmartDashesTypeNo;self.editor.smartInsertDeleteType=UITextSmartInsertDeleteTypeNo;
    self.editor.editable=!self.readOnly;self.editor.delegate=self;self.editor.keyboardDismissMode=UIScrollViewKeyboardDismissModeInteractive;
    self.editor.backgroundColor=UIColor.secondarySystemBackgroundColor;self.editor.textContainerInset=UIEdgeInsetsMake(12,12,12,12);
    self.status=[UILabel new];self.status.font=[UIFont preferredFontForTextStyle:UIFontTextStyleFootnote];self.status.numberOfLines=2;self.status.textColor=UIColor.secondaryLabelColor;
    UIStackView *stack=[[UIStackView alloc] initWithArrangedSubviews:@[self.status,self.editor]];stack.axis=UILayoutConstraintAxisVertical;stack.spacing=8;stack.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:stack];
    UILayoutGuide *g=self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[[stack.topAnchor constraintEqualToAnchor:g.topAnchor constant:8],[stack.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:16],[stack.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-16],[stack.bottomAnchor constraintEqualToAnchor:self.view.keyboardLayoutGuide.topAnchor constant:-8]]];
    UIBarButtonItem *find=[[UIBarButtonItem alloc] initWithTitle:@"Find" style:UIBarButtonItemStylePlain target:self action:@selector(findText)];
    UIBarButtonItem *save=[[UIBarButtonItem alloc] initWithTitle:@"Save" style:UIBarButtonItemStyleDone target:self action:@selector(saveFile)];
    self.navigationItem.rightBarButtonItems=self.readOnly?@[find]:@[save,find];[self textViewDidChange:self.editor];
}
- (void)viewWillAppear:(BOOL)animated{[super viewWillAppear:animated];self.oldGesture=self.navigationController.interactivePopGestureRecognizer.enabled;self.navigationController.interactivePopGestureRecognizer.enabled=NO;}
- (void)viewWillDisappear:(BOOL)animated{self.navigationController.interactivePopGestureRecognizer.enabled=self.oldGesture;[super viewWillDisappear:animated];}
- (NSData *)draft{return [self.editor.text dataUsingEncoding:NSUTF8StringEncoding];}
- (BOOL)dirty{return !self.readOnly&&!(self.original&&[[self draft] isEqualToData:self.original]);}
- (void)textViewDidChange:(UITextView *)view{
    (void)view;self.status.text=[NSString stringWithFormat:@"%@ • %@",self.relative,self.readOnly?@"Read only":[self dirty]?@"Unsaved":@"Saved"];
    if(!self.readOnly)self.navigationItem.rightBarButtonItems.firstObject.enabled=[self dirty];
}
- (void)saveFile{
    if(self.readOnly||![self dirty])return;
    NSData *next=[self draft];NSString *problem=RKWorkspaceSave(self.root,self.relative,self.original,next);
    if(problem){RKWorkspaceAlert(self,@"Not saved",problem);return;}
    self.original=next;[self textViewDidChange:self.editor];
}
- (void)goBack{
    if(![self dirty]){[self.navigationController popViewControllerAnimated:YES];return;}
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Unsaved changes" message:@"Save the file first, or discard this draft." preferredStyle:UIAlertControllerStyleAlert];
    [a addAction:[UIAlertAction actionWithTitle:@"Keep editing" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"Discard draft" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *action){[self.navigationController popViewControllerAnimated:YES];}]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)findText{
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Find in file" message:nil preferredStyle:UIAlertControllerStyleAlert];
    [a addTextFieldWithConfigurationHandler:^(UITextField *field){field.placeholder=@"Search text";field.autocorrectionType=UITextAutocorrectionTypeNo;}];
    [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"Find next" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        NSString *needle=a.textFields.firstObject.text;if(!needle.length)return;NSString *text=self.editor.text;
        NSUInteger start=MIN(NSMaxRange(self.editor.selectedRange),text.length);
        NSRange r=[text rangeOfString:needle options:NSCaseInsensitiveSearch range:NSMakeRange(start,text.length-start)];
        if(r.location==NSNotFound)r=[text rangeOfString:needle options:NSCaseInsensitiveSearch];
        if(r.location!=NSNotFound){self.editor.selectedRange=r;[self.editor scrollRangeToVisible:r];}
        else self.status.text=@"No match found.";
    }]];
    [self presentViewController:a animated:YES completion:nil];
}
- (NSArray<UIKeyCommand *> *)keyCommands{
    return @[[UIKeyCommand keyCommandWithInput:@"s" modifierFlags:UIKeyModifierCommand action:@selector(saveFile)],
        [UIKeyCommand keyCommandWithInput:@"f" modifierFlags:UIKeyModifierCommand action:@selector(findText)]];
}
@end
static void RKWorkspaceOpenEditor(UIViewController *owner,NSURL *root,NSString *relative,BOOL readOnly){
    RKSourceEditor *e=[RKSourceEditor new];e.root=root;e.relative=relative;e.readOnly=readOnly;[owner.navigationController pushViewController:e animated:YES];
}
@interface RKFileBrowser : UITableViewController <UISearchResultsUpdating>
@property(nonatomic,strong) NSURL *root;
@property(nonatomic,copy) NSString *relative;
@property(nonatomic) BOOL readOnly;
@property(nonatomic,strong) NSArray *rows,*filtered;
@end
@implementation RKFileBrowser
- (void)viewDidLoad{
    [super viewDidLoad];self.title=self.relative.length?self.relative.lastPathComponent:@"Project files";
    if(!self.readOnly)self.navigationItem.rightBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"New file" style:UIBarButtonItemStylePlain target:self action:@selector(createFile)];
    UISearchController *search=[[UISearchController alloc] initWithSearchResultsController:nil];search.searchResultsUpdater=self;search.obscuresBackgroundDuringPresentation=NO;self.navigationItem.searchController=search;self.definesPresentationContext=YES;
}
- (void)viewWillAppear:(BOOL)animated{[super viewWillAppear:animated];[self reloadFiles];}
- (void)createFile{
    if(self.readOnly||RKWorkspaceProtected(self.root,RKLoadProjectManifest(self.root,NULL)))return;
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"New text file" message:@"Creates an empty file. To compile a new source, add its relative path to the manifest." preferredStyle:UIAlertControllerStyleAlert];
    [a addTextFieldWithConfigurationHandler:^(UITextField *f){f.placeholder=@"helper.cpp";f.autocorrectionType=UITextAutocorrectionTypeNo;}];
    [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"Create" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        NSString *name=a.textFields.firstObject.text;
        if(!name.length||name.length>128||[name containsString:@"/"]||[name caseInsensitiveCompare:@"recompkit.json"]==NSOrderedSame){RKWorkspaceAlert(self,@"Not created",@"Choose a regular text filename.");return;}
        NSString *relative=self.relative.length?[self.relative stringByAppendingPathComponent:name]:name;
        int rc=RKEditCreate(self.root.fileSystemRepresentation,relative.UTF8String);
        if(rc){RKWorkspaceAlert(self,@"Not created",@"Filename is unsupported or already exists.");return;}
        [self reloadFiles];RKWorkspaceOpenEditor(self,self.root,relative,NO);
    }]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)reloadFiles{
    NSURL *folder=self.relative.length?RKProjectChild(self.root,self.relative,YES):self.root;
    NSMutableArray *rows=[NSMutableArray array];
    NSArray *children=folder?[NSFileManager.defaultManager contentsOfDirectoryAtURL:folder includingPropertiesForKeys:nil options:NSDirectoryEnumerationSkipsHiddenFiles error:NULL]:nil;
    for(NSURL *child in children){
        NSString *relative=self.relative.length?[self.relative stringByAppendingPathComponent:child.lastPathComponent]:child.lastPathComponent;
        BOOL dir=RKProjectChild(self.root,relative,YES)!=nil;
        BOOL file=RKProjectChild(self.root,relative,NO)!=nil;
        if(!dir&&!file)continue;
        [rows addObject:@{@"name":child.lastPathComponent,@"path":relative,@"dir":@(dir),@"editable":@(file&&RKEditPathAllowed(relative.UTF8String))}];
    }
    [rows sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"dir" ascending:NO],[NSSortDescriptor sortDescriptorWithKey:@"name" ascending:YES selector:@selector(localizedStandardCompare:)]]];
    self.rows=rows;[self updateSearchResultsForSearchController:self.navigationItem.searchController];
}
- (void)updateSearchResultsForSearchController:(UISearchController *)search{
    NSString *q=search.searchBar.text;self.filtered=q.length?[self.rows filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(NSDictionary *row,NSDictionary *bindings){return [row[@"name"] localizedCaseInsensitiveContainsString:q];}]]:self.rows;
    [self.tableView reloadData];
}
- (NSInteger)tableView:(UITableView *)t numberOfRowsInSection:(NSInteger)section{return self.filtered.count;}
- (UITableViewCell *)tableView:(UITableView *)t cellForRowAtIndexPath:(NSIndexPath *)idx{
    UITableViewCell *cell=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:nil];NSDictionary *r=self.filtered[idx.row];BOOL dir=[r[@"dir"] boolValue],editable=[r[@"editable"] boolValue];
    cell.textLabel.text=r[@"name"];cell.detailTextLabel.text=dir?@"Folder":editable?@"Text file":@"Binary or protected file";cell.imageView.image=[UIImage systemImageNamed:dir?@"folder":@"doc.text"];cell.accessoryType=dir||editable?UITableViewCellAccessoryDisclosureIndicator:UITableViewCellAccessoryNone;return cell;
}
- (void)tableView:(UITableView *)t didSelectRowAtIndexPath:(NSIndexPath *)idx{
    [t deselectRowAtIndexPath:idx animated:YES];NSDictionary *r=self.filtered[idx.row];
    if([r[@"dir"] boolValue]){RKFileBrowser *b=[[RKFileBrowser alloc] initWithStyle:UITableViewStyleInsetGrouped];b.root=self.root;b.relative=r[@"path"];b.readOnly=self.readOnly;[self.navigationController pushViewController:b animated:YES];}
    else if([r[@"editable"] boolValue])RKWorkspaceOpenEditor(self,self.root,r[@"path"],self.readOnly);
}
@end
@interface RKWorkspace : UITableViewController
@property(nonatomic,strong) NSURL *root;
@property(nonatomic,copy) void (^onBuild)(void);
@property(nonatomic,copy) void (^onBenchmark)(void);
@property(nonatomic,copy) void (^onCheckpoint)(void);
@property(nonatomic,strong) NSDictionary *manifest;
@property(nonatomic,strong) NSString *diagnostic;
@property(nonatomic,strong) NSArray *deps;
@end
@implementation RKWorkspace
- (void)viewWillAppear:(BOOL)animated{[super viewWillAppear:animated];[self reloadWorkspace];}
- (void)reloadWorkspace{
    NSString *why=nil;self.manifest=RKLoadProjectManifest(self.root,&why);self.diagnostic=why;
    self.title=self.manifest[@"name"]?:self.root.lastPathComponent;
    NSMutableArray *deps=[NSMutableArray array];
    for(NSDictionary *t in self.manifest[@"library_targets"])[deps addObject:@{@"name":t[@"name"],@"detail":[NSString stringWithFormat:@"%lu compiled sources",(unsigned long)[t[@"sources"] count]]}];
    for(NSDictionary *t in self.manifest[@"workspace_targets"])[deps addObject:@{@"name":t[@"name"],@"detail":[NSString stringWithFormat:@"Workspace module • depends on %@",[t[@"depends_on"] count]?[t[@"depends_on"] componentsJoinedByString:@", "]:@"none"]}];
    NSDictionary *kinds=@{@"static_libraries":@"Local archive",@"include_dirs":@"Include directory",@"frameworks":@"SDK framework",@"weak_frameworks":@"Weak SDK framework",@"embedded_frameworks":@"Embedded framework",@"system_libraries":@"SDK system library"};
    for(NSString *key in @[@"static_libraries",@"include_dirs",@"frameworks",@"weak_frameworks",@"embedded_frameworks",@"system_libraries"])for(NSString *name in self.manifest[key])[deps addObject:@{@"name":name,@"detail":kinds[key]}];
    self.deps=deps;[self.tableView reloadData];
}
- (NSInteger)numberOfSectionsInTableView:(UITableView *)t{return 3;}
- (NSInteger)tableView:(UITableView *)t numberOfRowsInSection:(NSInteger)s{return s==0?3:s==1?(RKProjectChild(self.root,@"generated-spec.json",NO)?4:3):MAX((NSUInteger)1,self.deps.count);}
- (NSString *)tableView:(UITableView *)t titleForHeaderInSection:(NSInteger)s{return @[@"Build",@"Project",@"Dependencies"][s];}
- (NSString *)tableView:(UITableView *)t titleForFooterInSection:(NSInteger)s{
    if(s==0)return self.diagnostic?:@"Builds run locally using the saved project. SDK required.";
    if(s==1&&RKWorkspaceProtected(self.root,self.manifest))return @"Self-host files are read-only to preserve future update hashes.";
    if(s==1&&RKProjectChild(self.root,@"portable.lock.json",NO))return @"Editing invalidates the original host export lock; re-export if verification is needed.";
    if(s==2)return self.manifest[@"workspace_targets"]?@"Workspace modules are built automatically in dependency order. No downloads or CMake execution.":@"Declared local and SDK dependencies. No downloads or CMake execution.";
    return nil;
}
- (UITableViewCell *)tableView:(UITableView *)t cellForRowAtIndexPath:(NSIndexPath *)idx{
    UITableViewCell *c=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:nil];
    if(idx.section==0){c.textLabel.text=@[@"Build project",@"Run A/B benchmark",@"Test stop after 12 objects"][idx.row];NSUInteger count=[self.manifest[@"sources"] count];for(NSDictionary *target in self.manifest[@"library_targets"])count+=[target[@"sources"] count];
        BOOL available=self.manifest&&(idx.row==0?self.onBuild!=nil:idx.row==1?(self.onBenchmark!=nil&&!self.manifest[@"workspace_targets"]&&[self.manifest[@"product_type"] isEqual:@"app"]):(self.onCheckpoint!=nil&&!self.manifest[@"workspace_targets"]&&count>12));c.textLabel.textColor=available?UIColor.labelColor:UIColor.tertiaryLabelColor;c.selectionStyle=available?UITableViewCellSelectionStyleDefault:UITableViewCellSelectionStyleNone;}
    else if(idx.section==1){c.textLabel.text=@[@"Browse files",@"Build configuration",@"Edit manifest",@"Prepare generated inputs"][idx.row];c.detailTextLabel.text=idx.row==1?[NSString stringWithFormat:@"Global optimization: -O%@",self.manifest[@"optimization"]?:@"?"]:idx.row==2?@"recompkit.json":nil;c.accessoryType=UITableViewCellAccessoryDisclosureIndicator;}
    else if(self.deps.count){NSDictionary *r=self.deps[idx.row];c.textLabel.text=r[@"name"];c.detailTextLabel.text=r[@"detail"];c.selectionStyle=UITableViewCellSelectionStyleNone;}
    else {c.textLabel.text=@"No dependencies listed";c.selectionStyle=UITableViewCellSelectionStyleNone;}
    return c;
}
- (void)tableView:(UITableView *)t didSelectRowAtIndexPath:(NSIndexPath *)idx{
    [t deselectRowAtIndexPath:idx animated:YES];
    if(idx.section==0&&self.manifest){
        NSUInteger count=[self.manifest[@"sources"] count];for(NSDictionary *target in self.manifest[@"library_targets"])count+=[target[@"sources"] count];
        if(idx.row==0&&self.onBuild)self.onBuild();else if(idx.row==1&&self.onBenchmark&&!self.manifest[@"workspace_targets"]&&[self.manifest[@"product_type"] isEqual:@"app"])self.onBenchmark();else if(idx.row==2&&self.onCheckpoint&&!self.manifest[@"workspace_targets"]&&count>12)self.onCheckpoint();
    }else if(idx.section==1){
        BOOL locked=RKWorkspaceProtected(self.root,self.manifest);
        if(idx.row==0){RKFileBrowser *b=[[RKFileBrowser alloc] initWithStyle:UITableViewStyleInsetGrouped];b.root=self.root;b.readOnly=locked;[self.navigationController pushViewController:b animated:YES];}
        else if(idx.row==2)RKWorkspaceOpenEditor(self,self.root,@"recompkit.json",locked);
        else if(idx.row==3){
            if(locked){RKWorkspaceAlert(self,@"Generated inputs",@"Self-host files are read-only.");return;}
            UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Prepare generated inputs" message:@"Render declarative templates and verify previous hashes. No scripts or compiler calls. Existing manual changes are refused." preferredStyle:UIAlertControllerStyleAlert];
            [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
            [a addAction:[UIAlertAction actionWithTitle:@"Prepare" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
                NSString *why=nil;NSDictionary *report=RKGeneratedPrepare(self.root,YES,&why);[self reloadWorkspace];
                RKWorkspaceAlert(self,report?@"Generated inputs ready":@"Preparation refused",report?[NSString stringWithFormat:@"%@ outputs, %@ changed.",report[@"outputs"],report[@"changed"]]:(why?:@"Invalid generated specification."));
            }]];[self presentViewController:a animated:YES completion:nil];
        }
        else if(idx.row==1){
            if(locked||!self.manifest){RKWorkspaceAlert(self,@"Configuration",locked?@"Self-host configuration is read-only.":@"Repair the manifest first.");return;}
            NSData *old=RKWorkspaceRead(self.root,@"recompkit.json");id raw=old?[NSJSONSerialization JSONObjectWithData:old options:NSJSONReadingMutableContainers error:NULL]:nil;
            if(![raw isKindOfClass:NSMutableDictionary.class]){RKWorkspaceAlert(self,@"Configuration",@"Manifest unavailable.");return;}
            UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Global optimization" message:@"Explicit per-library settings remain unchanged. Choose a level to save it to the manifest." preferredStyle:UIAlertControllerStyleAlert];
            [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
            for(NSString *level in @[@"0",@"1",@"2",@"3",@"s",@"z"])[a addAction:[UIAlertAction actionWithTitle:[@"-O" stringByAppendingString:level] style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
                raw[@"optimization"]=level;NSData *next=[NSJSONSerialization dataWithJSONObject:raw options:NSJSONWritingPrettyPrinted|NSJSONWritingSortedKeys error:NULL];
                NSString *problem=RKWorkspaceSave(self.root,@"recompkit.json",old,next);if(problem)RKWorkspaceAlert(self,@"Not saved",problem);else [self reloadWorkspace];
            }]];
            [self presentViewController:a animated:YES completion:nil];
        }
    }
}
@end
@interface RKWorkspaceList : UITableViewController
@property(nonatomic,strong) NSURL *projects;
@property(nonatomic,strong) NSArray *rows;
@property(nonatomic,copy) void (^openProject)(NSString *);
@end
@implementation RKWorkspaceList
- (void)viewDidLoad{
    [super viewDidLoad];self.title=@"Projects";self.navigationItem.rightBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"New" style:UIBarButtonItemStylePlain target:self action:@selector(createProject)];
    self.refreshControl=[UIRefreshControl new];[self.refreshControl addTarget:self action:@selector(reloadProjects) forControlEvents:UIControlEventValueChanged];
}
- (void)viewWillAppear:(BOOL)animated{[super viewWillAppear:animated];[self reloadProjects];}
- (void)reloadProjects{
    NSMutableArray *rows=[NSMutableArray array];
    NSArray *children=self.projects?[NSFileManager.defaultManager contentsOfDirectoryAtURL:self.projects includingPropertiesForKeys:nil options:NSDirectoryEnumerationSkipsHiddenFiles error:NULL]:nil;
    for(NSURL *child in children){
        NSURL *root=RKProjectChild(self.projects,child.lastPathComponent,YES);
        if(!root)continue;
        NSString *why=nil;NSDictionary *m=RKLoadProjectManifest(root,&why);NSUInteger n=[m[@"sources"] count];
        for(NSDictionary *t in m[@"library_targets"])n+=[t[@"sources"] count];
        [rows addObject:@{@"folder":root.lastPathComponent,@"name":m[@"name"]?:root.lastPathComponent,@"detail":m?[NSString stringWithFormat:@"%@ • %lu sources",root.lastPathComponent,(unsigned long)n]:(why?:@"Invalid manifest")}];
    }
    [rows sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"folder" ascending:YES selector:@selector(localizedStandardCompare:)]]];self.rows=rows;[self.tableView reloadData];[self.refreshControl endRefreshing];
}
- (NSInteger)tableView:(UITableView *)t numberOfRowsInSection:(NSInteger)section{return self.rows.count;}
- (UITableViewCell *)tableView:(UITableView *)t cellForRowAtIndexPath:(NSIndexPath *)idx{
    UITableViewCell *c=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:nil];NSDictionary *r=self.rows[idx.row];c.textLabel.text=r[@"name"];c.detailTextLabel.text=r[@"detail"];c.detailTextLabel.numberOfLines=2;c.accessoryType=UITableViewCellAccessoryDisclosureIndicator;return c;
}
- (void)tableView:(UITableView *)t didSelectRowAtIndexPath:(NSIndexPath *)idx{
    [t deselectRowAtIndexPath:idx animated:YES];if(self.openProject)self.openProject(self.rows[idx.row][@"folder"]);
}
- (void)createProject{
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"New C++ app" message:@"Creates an original UIKit + C++ starter, with a unique bundle ID. No build starts." preferredStyle:UIAlertControllerStyleAlert];
    [a addTextFieldWithConfigurationHandler:^(UITextField *f){f.placeholder=@"MyProject";f.autocorrectionType=UITextAutocorrectionTypeNo;}];
    [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
    [a addAction:[UIAlertAction actionWithTitle:@"Create" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        NSString *name=a.textFields.firstObject.text;
        if(!name.length||name.length>48||[name rangeOfString:@"\\A[A-Za-z][A-Za-z0-9_-]*\\z" options:NSRegularExpressionSearch].location==NSNotFound||[name.lowercaseString hasPrefix:@"selfhostproject"]){RKWorkspaceAlert(self,@"Invalid name",@"Use 1–48 letters, digits, underscores or hyphens, beginning with a letter.");return;}
        NSURL *dest=[self.projects URLByAppendingPathComponent:name isDirectory:YES];
        if(!RKImportRealDirectory(self.projects)||!RKImportAbsent(dest)){RKWorkspaceAlert(self,@"Not created",@"Project already exists or Projects is unavailable.");return;}
        NSURL *temp=[self.projects URLByAppendingPathComponent:[@".rk-new-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
        NSFileManager *fm=NSFileManager.defaultManager;
        if(![fm createDirectoryAtURL:temp withIntermediateDirectories:NO attributes:nil error:NULL]){RKWorkspaceAlert(self,@"Not created",@"Cannot create staging folder.");return;}
        @try {
            NSString *bundle=[@"dev.recompkit.project." stringByAppendingString:NSUUID.UUID.UUIDString.lowercaseString];
            NSDictionary *manifest=@{@"schema":@2,@"name":name,@"bundle_id":bundle,@"version":@"1.0",@"build":@"1",@"sources":@[@"main.mm",@"logic.cpp"],@"optimization":@"1",@"frameworks":@[@"UIKit",@"Foundation"]};
            NSData *json=[NSJSONSerialization dataWithJSONObject:manifest options:NSJSONWritingPrettyPrinted|NSJSONWritingSortedKeys error:NULL];
            NSString *source=@"#import <UIKit/UIKit.h>\nint project_result();\n@interface StarterDelegate : UIResponder <UIApplicationDelegate>\n@property(nonatomic,strong) UIWindow *window;\n@end\n@implementation StarterDelegate\n- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {\n    self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];\n    UIViewController *vc=[UIViewController new];\n    vc.view.backgroundColor=UIColor.systemBackgroundColor;\n    UILabel *label=[UILabel new];\n    label.translatesAutoresizingMaskIntoConstraints=NO;\n    label.text=[NSString stringWithFormat:@\"Result: %d\",project_result()];\n    [vc.view addSubview:label];\n    [NSLayoutConstraint activateConstraints:@[[label.centerXAnchor constraintEqualToAnchor:vc.view.centerXAnchor],[label.centerYAnchor constraintEqualToAnchor:vc.view.centerYAnchor]]];\n    self.window.rootViewController=vc;[self.window makeKeyAndVisible];return YES;\n}\n@end\nint main(int argc,char **argv){@autoreleasepool{return UIApplicationMain(argc,argv,nil,NSStringFromClass(StarterDelegate.class));}}\n";
            BOOL ok=json&&[json writeToURL:[temp URLByAppendingPathComponent:@"recompkit.json"] options:NSDataWritingWithoutOverwriting error:NULL]&&
                [source writeToURL:[temp URLByAppendingPathComponent:@"main.mm"] atomically:YES encoding:NSUTF8StringEncoding error:NULL]&&
                [@"int project_result() { return 84; }\n" writeToURL:[temp URLByAppendingPathComponent:@"logic.cpp"] atomically:YES encoding:NSUTF8StringEncoding error:NULL]&&RKLoadProjectManifest(temp,NULL)!=nil;
            if(!ok||!RKImportAbsent(dest)||![fm moveItemAtURL:temp toURL:dest error:NULL]){RKWorkspaceAlert(self,@"Not created",@"Starter validation or publication failed. Existing projects unchanged.");return;}
            [self reloadProjects];if(self.openProject)self.openProject(name);
        }@finally{[fm removeItemAtURL:temp error:NULL];}
    }]];
    [self presentViewController:a animated:YES completion:nil];
}
@end
