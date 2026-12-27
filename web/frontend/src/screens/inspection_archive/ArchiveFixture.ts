// Archive navigation state. Actual records come only from the Storage media plane.
export const archiveTabs=["Inspections","Completeness","Files","Export"] as const;
export type ArchiveTab=typeof archiveTabs[number];
export type ArchiveView={tab:ArchiveTab;fileGrid:boolean};
export function initialArchive():ArchiveView {return {tab:"Inspections",fileGrid:true};}
