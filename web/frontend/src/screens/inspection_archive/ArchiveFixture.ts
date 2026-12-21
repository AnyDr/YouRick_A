// Fixed illustrative data for HUD-06 layout review. No catalogue or filesystem access.
export type SlotStatus = "Accepted"|"Missing"|"Failed"|"Pending"|"N/A"|"Unknown";
export type Slot = {id:string;point:string;station:number;camera:string;status:SlotStatus};
export const cameras=["CAM01","CAM02","CAM03","CAM04"];
const examples:Record<string,SlotStatus>={"P003-CAM03":"Missing","P005-CAM02":"Failed","P006-CAM03":"Pending","P006-CAM04":"N/A"};
export const points=Array.from({length:6},(_,i)=>({id:"P00"+(i+1),station:21.5+i*.5}));
export const slots:Slot[]=points.flatMap(p=>cameras.map(camera=>({id:p.id+"-"+camera,point:p.id,station:p.station,camera,status:examples[p.id+"-"+camera]??"Accepted"})));
export const expected=slots.filter(s=>s.status!=="N/A").length;
export const accepted=slots.filter(s=>s.status==="Accepted").length;
export const completePoints=points.filter(p=>slots.filter(s=>s.point===p.id).every(s=>s.status==="Accepted"||s.status==="N/A")).length;
export type ArchiveMedia={id:string;name:string;camera:string;station:number|null;category:"Inspection"|"Identification"|"TEST";available:boolean;size:number|null;date:string;slot?:string;note?:boolean};
export const media:ArchiveMedia[]=[
  ...slots.filter(s=>s.status==="Accepted").map((s,i):ArchiveMedia=>({id:"TEST-F"+String(i+1).padStart(3,"0"),name:"F"+String(i+1).padStart(6,"0")+".jpg",camera:s.camera,station:s.station,category:"Inspection",available:i!==0,size:i===0?null:5.8+(i%4)*.1,date:"2026-12-08 10:"+String(i).padStart(2,"0"),slot:s.id,note:i===5})),
  {id:"TEST-ID-01",name:"Blade serial.jpg",camera:"Remote",station:null,category:"Identification",available:false,size:null,date:"2026-12-08 09:00"},
  {id:"TEST-SAMPLE",name:"Illustrative blade.svg",camera:"—",station:null,category:"TEST",available:true,size:null,date:"2026-12-08 11:00"}
];
export const localMediaSize=media.filter(m=>m.category==="Inspection"&&m.available).reduce((sum,m)=>sum+(m.size??0),0);
export const missionId="M-014-A-01";
export const objectIdentity="ARKONA WTG014 Turbine 014 Blade A SN782341 Chamber 1 08 Dec 2026 "+missionId;
export const folders=["All media",...cameras,"Identification","TEST"];
export const archiveTabs=["Inspections","Completeness","Files","Export"] as const;
export type ArchiveTab=typeof archiveTabs[number];
export type ArchiveView={
  tab:ArchiveTab; mission:"inspection"|"test"; expanded:string[]; query:string; camera:string; mediaState:string; grid:boolean;
  selected:string; sort:"newest"|"oldest"; incomplete:boolean; slot:string; folder:string; fileQuery:string; fileGrid:boolean; fileSelected:string;
  scope:string; transport:string; storage:boolean;
};
export function initialArchive():ArchiveView {return {tab:"Inspections",mission:"inspection",expanded:["farm","turbine","campaign","blade","chamber","files-root","files-farm","files-turbine"],query:"",camera:"All cameras",mediaState:"All states",grid:true,selected:"",sort:"newest",incomplete:false,slot:"P003-CAM03",folder:"All media",fileQuery:"",fileGrid:true,fileSelected:"",scope:"Mission",transport:"USB3 → GbE",storage:false};}
