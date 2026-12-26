import type {DataRecord} from "../store/webStateStore";

export const PROGRAM_IDS = ["robot.program.status"] as const;
export type ProgramMode = "MAN"|"AUTO";
export type ProgramState = Readonly<{
  mode:ProgramMode; program:"IDLE"|"RUN"|"PAUSE"; revision:number; logic_instance:string;
}>;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

// Only a fresh publication from the registered producer is a program state.
export function readProgram(record:DataRecord|null|undefined):ProgramState|null {
  if(record?.source!=="LIVE"||record.validity!=="VALID"||record.producer!=="robot.logic.program")return null;
  const raw=record.value;
  if(!raw||typeof raw!=="object"||Array.isArray(raw))return null;
  const v=raw as Record<string,unknown>;
  if(v.namespace!=="LIVE"||!(v.mode==="MAN"||v.mode==="AUTO")||
    !(v.program==="IDLE"||v.program==="RUN"||v.program==="PAUSE")||
    typeof v.revision!=="number"||!Number.isSafeInteger(v.revision)||v.revision<1||
    typeof v.logic_instance!=="string"||!uuid.test(v.logic_instance))return null;
  return {mode:v.mode,program:v.program,revision:v.revision,logic_instance:v.logic_instance};
}
