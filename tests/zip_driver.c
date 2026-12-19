#include "rk_zip.h"
#include <stdio.h>
int main(int argc,char **argv){
  if(argc!=5)return 2;
  rk_zip_entry e[]={{"Payload/LocalTest.app/LocalTest",argv[2]},{argv[4],argv[3]}};
  return rk_zip_store(argv[1],e,2)?1:0;
}
