using System.Web.Script.Serialization;
using System.Collections.Generic;
using System.Reflection;
using System;
using System.Runtime.InteropServices;
using System.IO;
using System.Text;
[ComImport,Guid("00000001-0000-0000-C000-000000000046"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface Factory {
    void CreateInstance(IntPtr outer,ref Guid iid,[MarshalAs(UnmanagedType.Interface)]out IGtd obj);
}
[ComImport,Guid("9109D484-81D1-4E90-A342-E9B4957F91E0"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IGtd {
  int OpenProject([MarshalAs(UnmanagedType.BStr)]string path,short timeout,[MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] out byte[] id);
  void SkipPassword();
  int SaveProject([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id);
  void Skip3();void Skip4();void Skip5();
  int CloseProject([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id);
  int Groups([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,[MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_I4)]out int[] groups,out int size);
  int CommentNumbers([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_I4)]out int[] list,out int size);
  int Columns([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_I4)]out int[] list,out int size);
  void Skip10();void Skip11();int ExportGroup([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.BStr)]string path,int format,int filetype);
  int ImportGroup([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.BStr)]string path,int mode);
  void Skip14();void Skip15();void Skip16();void Skip17();void Skip18();
  void Skip19();void Skip20();void Skip21();void Skip22();void Skip23();
  int LabelGroups([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,[MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_I4)]out int[] list,out int size);
  void Skip25();void Skip26();void Skip27();
  int ExportLabels([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.BStr)]string path,int filetype);
  int ImportLabels([In,MarshalAs(UnmanagedType.SafeArray,SafeArraySubType=VarEnum.VT_UI1)] ref byte[] id,int group,[MarshalAs(UnmanagedType.BStr)]string path,int mode);
}
class Bridge {
 [DllImport("GTD3COMServer.dll",ExactSpelling=true,PreserveSig=false)]
 static extern void DllGetClassObject(ref Guid cls,ref Guid iid,[MarshalAs(UnmanagedType.Interface)] out Factory factory);
 static IGtd Create(){
  Guid cls=new Guid("9CBA0B3A-997C-420F-B520-E1276839EAAF"), iid=typeof(Factory).GUID;
  Factory f;
  DllGetClassObject(ref cls,ref iid,out f);
  IGtd g;
  iid=typeof(IGtd).GUID;
  f.CreateInstance(IntPtr.Zero,ref iid,out g);
  return g;
 }
 // Bind our own helper and descendants to a lifetime-limited job.
 [DllImport("kernel32",SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr attr,string name);
 [DllImport("kernel32",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr h,int kind,byte[] info,int length);
 [DllImport("kernel32",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr h,IntPtr p);
 static void Scope(){
   IntPtr job=CreateJobObject(IntPtr.Zero,null);
   var limits=new byte[112]; // x86 JOBOBJECT_EXTENDED_LIMIT_INFORMATION
   BitConverter.GetBytes(0x2000).CopyTo(limits,16);
   if(job==IntPtr.Zero || !SetInformationJobObject(job,9,limits,limits.Length)
      || !AssignProcessToJobObject(job,System.Diagnostics.Process.GetCurrentProcess().Handle))
       throw new System.ComponentModel.Win32Exception();
 }
 // Only operate on a private copy supplied by the local Python wrapper.
 static void Check(int rc,string method){
  if(rc!=0)throw new InvalidOperationException(method+" returned "+rc);
 }
 static int[] ListChecked(int rc,int[] data,int count,string method){
  Check(rc,method);
  if(data==null && count==0)return new int[0];
  if(data==null || data.Length!=count)throw new InvalidDataException(method+" count mismatch");
  return data;
 }
 static JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=67108864};
 public sealed class Change {
   public int group {get;set;}
   public bool label {get;set;}
 }
 [STAThread] static int Main(string[] args){
  try {
   Console.OutputEncoding=new UTF8Encoding(false);
   if(args.Length!=2 || Path.GetFileName(args[0])!="working.GTX" || !File.Exists(args[0]))
    throw new ArgumentException("Expected working.GTX and JSON output path");
   string dir=Path.GetDirectoryName(args[0]);
   Scope();
   var g=Create(); byte[] id;
   Check(g.OpenProject(args[0],30,out id),"OpenProject");
   string result;
   try {
    int[] groups,labels;int count;
    int rc=g.Groups(ref id,out groups,out count);
    if(rc==9 && count==0)groups=new int[0];else ListChecked(rc,groups,count,"Groups");
    int lr=g.LabelGroups(ref id,out labels,out count);
    if(lr==9 && count==0)labels=new int[0];else ListChecked(lr,labels,count,"LabelGroups");
    string input=Console.In.ReadToEnd();
    if(!String.IsNullOrWhiteSpace(input)){
     var data=Encoding.UTF8.GetString(Convert.FromBase64String(input));
     var changes=json.Deserialize<Change[]>(data);
     foreach(Change change in changes){
      string file=Path.Combine(dir,"in"+(change.label?"L":"C")+change.group+".txt");
      if(!File.Exists(file))throw new FileNotFoundException("Missing input");
      if(change.label)Check(g.ImportLabels(ref id,change.group,file,0),"ImportLabels");
      else Check(g.ImportGroup(ref id,change.group,file,1),"ImportGroup");
     }
     Check(g.SaveProject(ref id),"SaveProject");
    }
    foreach(int n in groups)Check(g.ExportGroup(ref id,n,Path.Combine(dir,"C"+n+".txt"),0,1),"Export "+n);
    foreach(int n in labels)Check(g.ExportLabels(ref id,n,Path.Combine(dir,"L"+n+".txt"),1),"Label export "+n);
    result=json.Serialize(new {groups,labels,commentCode=rc,labelCode=lr});
   } finally {Check(g.CloseProject(ref id),"CloseProject");}
   using(var file=new FileStream(args[1],FileMode.CreateNew,FileAccess.Write))
   using(var sw=new StreamWriter(file,new UTF8Encoding(false)))sw.Write(result);
   return 0;
  }catch(Exception ex){Console.Error.WriteLine(ex.Message);return 1;}
 }
}
