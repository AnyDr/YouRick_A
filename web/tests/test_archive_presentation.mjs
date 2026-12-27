import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {archiveCapacity,initialArchive,archiveTabs} from "../frontend/src/screens/inspection_archive/ArchiveFixture.ts";
const row=(patch={})=>({source:"LIVE",validity:"VALID",provenance:"REPORTED",value:{total_bytes:100,free_bytes:40,reserved_bytes:5,reserve_bytes:10,admissible_bytes:25,pressure:"NORMAL"},...patch});
test("working-volume capacity requires valid current Storage observations",()=>{
  assert.deepEqual(archiveCapacity(row(),true),{total:100,free:40,used:60,reserved:5,reserve:10,admissible:25,pressure:"NORMAL"});
  for(const record of [row({source:"TEST"}),row({validity:"STALE"}),row({value:{...row().value,admissible_bytes:80}}),row({value:{...row().value,pressure:"WARNING"}}),null])
    assert.equal(archiveCapacity(record,true),null);
  assert.equal(archiveCapacity(row(),false),null);
  assert.equal(initialArchive().storage,false);
});
test("archive restores presentation without pretending TEST is a planned Mission or enabling export/deletion",()=>{
  const s=readFileSync(new URL("../frontend/src/screens/inspection_archive/InspectionArchive.tsx",import.meta.url),"utf8");
  assert.match(s,/TEST captures do not count toward inspection completeness/);
  assert.match(s,/useLiveGroup\(ARCHIVE_CAPACITY_IDS,allowed&&view.storage\)/);
  for(const label of ["Start export","Sync to Server","Selective Cleanup","Clean All Verified","Retry / Resume"])
    assert.ok(s.includes('disabled>'+label+'</button>'));
  assert.doesNotMatch(s,/method:"POST"|method:"DELETE"/);
});

test("Inspections is the single catalogue and media browser",()=>{
  assert.deepEqual(archiveTabs,["Inspections","Completeness","Export"]);
  const s=readFileSync(new URL("../frontend/src/screens/inspection_archive/InspectionArchive.tsx",import.meta.url),"utf8");
  assert.doesNotMatch(s,/view\.tab==="Files"/);
  for(const entry of ["Objects / Missions","TEST · Diagnostic captures","Inspection media · DEMO","/api/v1/media/diagnostic?cursor=","Previous page","Next page","Grid","List","Refresh","/playback","Completeness","ArchiveExport"]) assert.ok(s.includes(entry),entry);
  assert.match(s,/x\.availability!=="VERIFIED"/);
});
