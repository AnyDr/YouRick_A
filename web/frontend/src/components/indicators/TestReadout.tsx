import { useData } from "../../store/WebStateProvider";
import { testNumber, testText, type TestDataId } from "./testPresentation";

// Read-only selective subscription to the already-synchronized static group.
// No polling, demand acquisition, fallback, or alteration of local drafts.
export function useTestNumber(id:TestDataId):number|null {
  return testNumber(id,useData(id));
}

export function TestReadout({id,showUnit=true}:{id:TestDataId;showUnit?:boolean}) {
  return <>{testText(id,useData(id),showUnit)}</>;
}
