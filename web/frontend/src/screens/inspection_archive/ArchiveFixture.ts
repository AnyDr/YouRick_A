import type {DataRecord} from "../../store/webStateStore";
// Archive navigation state. Actual records come only from the Storage media plane.
export const archiveTabs=["Inspections","Completeness","Files","Export"] as const;
export type ArchiveTab=typeof archiveTabs[number];
export const exportScopes=["Mission","Blade","Campaign","Turbine","All pending"] as const;
export const exportTransports=["USB3 → GbE","External USB3 SSD","Wi-Fi","Server Sync"] as const;
export type ArchiveView={tab:ArchiveTab;fileGrid:boolean;storage:boolean;scope:typeof exportScopes[number];transport:typeof exportTransports[number]};
export function initialArchive():ArchiveView {return {tab:"Inspections",fileGrid:true,storage:false,scope:"Mission",transport:"USB3 → GbE"};}

export const ARCHIVE_CAPACITY_IDS=["storage.service.capacity"] as const;
// Storage's working volume, not estimates from catalogue pages or root FS.
export function archiveCapacity(record:DataRecord|null|undefined,synchronized:boolean) {
  if(!synchronized||record?.source!=="LIVE"||record.validity!=="VALID"||record.provenance==="FIXTURE")return null;
  const value=record.value;
  if(!value||typeof value!=="object"||Array.isArray(value))return null;
  const v=value as Record<string,unknown>;
  const fields=["total_bytes","free_bytes","reserved_bytes","reserve_bytes","admissible_bytes"] as const;
  if(!fields.every(key=>typeof v[key]==="number"&&Number.isSafeInteger(v[key])&&Number(v[key])>=0))return null;
  const [total,free,reserved,reserve,admissible]=fields.map(key=>Number(v[key]));
  if(total<=0||free>total||admissible!==Math.max(0,free-reserved-reserve))return null;
  const used=total-free;
  if(v.pressure!==(used*100>=total*90?"CRITICAL":used*100>=total*80?"WARNING":"NORMAL"))return null;
  return {total,free,used,reserved,reserve,admissible,pressure:v.pressure as "NORMAL"|"WARNING"|"CRITICAL"};
}
