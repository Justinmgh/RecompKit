#pragma once
#import <UIKit/UIKit.h>
#import "rk_project.h"

@interface RKProjectList : UITableViewController
@property(nonatomic,strong) NSURL *projects;
@property(nonatomic,copy) void (^onSelect)(NSString *folder);
@property(nonatomic,copy) void (^onCheckpoint)(NSString *folder);
@property(nonatomic,strong) NSArray<NSDictionary *> *rows;
@end
@implementation RKProjectList
- (void)viewDidLoad{
    [super viewDidLoad];self.title=@"Projects";
    self.refreshControl=[UIRefreshControl new];
    [self.refreshControl addTarget:self action:@selector(reloadProjects) forControlEvents:UIControlEventValueChanged];
}
- (void)viewWillAppear:(BOOL)animated{
    [super viewWillAppear:animated];[self reloadProjects];
}
- (void)reloadProjects{
    NSFileManager *fm=NSFileManager.defaultManager;
    NSMutableArray *rows=[NSMutableArray array];
    NSArray<NSURL *> *children=self.projects?[fm contentsOfDirectoryAtURL:self.projects includingPropertiesForKeys:nil options:NSDirectoryEnumerationSkipsHiddenFiles error:NULL]:nil;
    for(NSURL *child in children){
        NSString *folder=child.lastPathComponent;
        NSURL *project=RKProjectChild(self.projects,folder,YES);
        if(!project)continue;
        NSString *problem=nil;NSDictionary *manifest=RKLoadProjectManifest(project,&problem);
        NSUInteger sourceCount=[manifest[@"sources"] count];
        for(NSDictionary *target in manifest[@"library_targets"])sourceCount+=[target[@"sources"] count];
        NSString *kind=[manifest[@"product_type"] isEqual:@"static_library"]?@"Archive":@"App";
        [rows addObject:@{@"folder":folder,@"name":manifest[@"name"]?:folder,
            @"detail":manifest?[NSString stringWithFormat:@"%@ • %@ • %lu sources • %lu libraries",folder,kind,(unsigned long)sourceCount,(unsigned long)([manifest[@"static_libraries"] count]+[manifest[@"library_targets"] count])]:(problem?:@"Invalid manifest"),
            @"ready":@(manifest!=nil),@"checkpoint":@(manifest!=nil&&sourceCount>12)}];
    }
    [rows sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"folder" ascending:YES selector:@selector(localizedStandardCompare:)]]];
    self.rows=rows;
    UILabel *empty=[UILabel new];empty.numberOfLines=0;empty.textAlignment=NSTextAlignmentCenter;empty.textColor=UIColor.secondaryLabelColor;
    empty.text=@"Copy a project folder containing recompkit.json into RecompKit > Projects, then pull to refresh.";
    self.tableView.backgroundView=rows.count?nil:empty;
    [self.tableView reloadData];[self.refreshControl endRefreshing];
}
- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section{return self.rows.count;}
- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath{
    UITableViewCell *cell=[tableView dequeueReusableCellWithIdentifier:@"project"];
    if(!cell)cell=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"project"];
    NSDictionary *row=self.rows[indexPath.row];BOOL ready=[row[@"ready"] boolValue];
    cell.textLabel.text=row[@"name"];cell.detailTextLabel.text=row[@"detail"];cell.detailTextLabel.numberOfLines=2;
    cell.detailTextLabel.textColor=ready?UIColor.secondaryLabelColor:UIColor.systemOrangeColor;
    cell.accessoryType=ready?UITableViewCellAccessoryDisclosureIndicator:UITableViewCellAccessoryNone;
    cell.selectionStyle=ready?UITableViewCellSelectionStyleDefault:UITableViewCellSelectionStyleNone;
    return cell;
}
- (UIContextMenuConfiguration *)tableView:(UITableView *)tableView contextMenuConfigurationForRowAtIndexPath:(NSIndexPath *)indexPath point:(CGPoint)point {
    (void)tableView;(void)point;
    NSDictionary *row=self.rows[indexPath.row];
    if(![row[@"checkpoint"] boolValue]||!self.onCheckpoint)return nil;
    NSString *folder=row[@"folder"];
    __weak RKProjectList *weakSelf=self;
    return [UIContextMenuConfiguration configurationWithIdentifier:nil previewProvider:nil actionProvider:^UIMenu *(NSArray<UIMenuElement *> *suggestedActions){
        (void)suggestedActions;
        UIAction *action=[UIAction actionWithTitle:@"Test stop after 12 objects" image:nil identifier:nil handler:^(__kindof UIAction *item){
            (void)item;RKProjectList *list=weakSelf;if(list.onCheckpoint)list.onCheckpoint(folder);
        }];
        return [UIMenu menuWithTitle:@"" children:@[action]];
    }];
}
- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath{
    [tableView deselectRowAtIndexPath:indexPath animated:YES];
    NSDictionary *row=self.rows[indexPath.row];
    if(![row[@"ready"] boolValue])return;
    if(self.onSelect)self.onSelect(row[@"folder"]);
}
@end
