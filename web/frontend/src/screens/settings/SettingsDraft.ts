// HUD-07 visual-only fixture. Values and input bounds are not hardware registry limits.
export const settingsTabs=["Operation","Vision","Motion","Light / Audio","Network","System"] as const;
export type SettingsTab=typeof settingsTabs[number];
export const cameraOptions={
  format:["JPEG","RAW"],resolution:["Full","Reduced"],quality:["95%","90%","85%"],
  exposure:["Auto","Manual"],gain:["Auto","Manual"],whiteBalance:["Auto","Daylight","Tungsten"],antiFlicker:["Auto","50 Hz","60 Hz","Off"]
} as const;
export type CameraDraft={ [K in keyof typeof cameraOptions]:string };
type StartupLight={brightness:number;cct:number};
type SearchLight={brightness:number;on:boolean};
export type SettingsDraft={
  operation:{interval:string;maxSpeed:string;recordVideo:boolean};
  cameras:CameraDraft[];
  stream:{profile:string;bitrate:string;exposure:string;whiteBalance:string;adaptation:boolean};
  motion:{drive:number;turn:number;pan:number;tilt:number};
  startup:{zones:StartupLight[];mid:SearchLight;far:SearchLight};
  audio:{mute:boolean;language:string};
  system:{language:string;timezone:string;theme:string;font:string;crosshair:boolean;terminal:string};
};
export type SettingsPreview={revision:number;values:SettingsDraft};
export function initialSettings():SettingsPreview {
  return {revision:0,values:{
    operation:{interval:"0.50",maxSpeed:"0.50",recordVideo:false},
    cameras:Array.from({length:4},()=>({format:"JPEG",resolution:"Full",quality:"95%",exposure:"Auto",gain:"Auto",whiteBalance:"Auto",antiFlicker:"Auto"})),
    stream:{profile:"720p / 30 FPS",bitrate:"Auto",exposure:"Auto",whiteBalance:"Auto",adaptation:true},
    motion:{drive:100,turn:100,pan:100,tilt:100},
    startup:{zones:Array.from({length:8},()=>({brightness:60,cct:4000})),mid:{brightness:60,on:true},far:{brightness:30,on:false}},
    audio:{mute:false,language:"English"},
    system:{language:"English",timezone:"Europe/Berlin",theme:"Dark",font:"Current",crosshair:true,terminal:"iPad mini"}
  }};
}
// Local input validation only. Qualified device limits and authorization remain unknown.
export function validSettingsDraft(draft:SettingsDraft):boolean {
  const within=(raw:string,min:number,max:number)=>raw.trim()!==""&&Number.isFinite(Number(raw))&&Number(raw)>=min&&Number(raw)<=max;
  return within(draft.operation.interval,.1,5)&&within(draft.operation.maxSpeed,.05,1);
}
export function cameraValue(cameras:CameraDraft[],ids:number[],field:keyof CameraDraft):string {
  const v=cameras[ids[0]][field];return ids.every(i=>cameras[i][field]===v)?v:"MIXED";
}
export function changeCameras(cameras:CameraDraft[],ids:number[],field:keyof CameraDraft,value:string):CameraDraft[] {
  return cameras.map((cam,i)=>ids.includes(i)?{...cam,[field]:value}:cam);
}
export const settingsDirty=(a:SettingsDraft,b:SettingsDraft)=>JSON.stringify(a)!==JSON.stringify(b);
