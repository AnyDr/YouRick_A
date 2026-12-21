import type { DataRecord } from "../../store/webStateStore";

// Display precision/units only. Values always come from the authoritative Store.
// No separate fixture, source selection, safety thresholds or command logic.
const FORMATS = {
  "power.battery.a.voltage":[1," V"],
  "power.battery.a.current":[1," A"],
  "power.battery.a.soc":[0,"%"],
  "power.battery.a.temperature":[1," °C"],
  "power.battery.b.voltage":[1," V"],
  "power.battery.b.current":[1," A"],
  "power.battery.b.soc":[0,"%"],
  "power.battery.b.temperature":[1," °C"],
  "power.battery.dji.soc":[0,"%"],
  "motion.velocity.x.measured":[2," m/s"],
  "motion.velocity.y.measured":[2," m/s"],
  "motion.yaw_rate.measured":[1," °/s"],
  "motion.blade_station":[2," m"],
  "navigation.clearance.front":[2," m"],
  "navigation.clearance.rear":[2," m"],
  "navigation.clearance.left":[2," m"],
  "navigation.clearance.right":[2," m"],
  "navigation.attitude.roll":[1,"°"],
  "navigation.attitude.pitch":[1,"°"],
  "navigation.attitude.yaw":[1,"°"],
  "peripherals.ptz.pan.measured":[0,"°"],
  "peripherals.ptz.tilt.measured":[0,"°"],
  "peripherals.esp32.temperature":[1," °C"],
  "network.wifi.rssi":[0," dBm"]
} as const;
export type TestDataId = keyof typeof FORMATS;
export const TEST_IDS = Object.freeze(Object.keys(FORMATS) as TestDataId[]);

export function testNumber(id:TestDataId, record:DataRecord|null|undefined):number|null {
  if(record?.id!==id || record.source!=="TEST" || record.validity!=="VALID" ||
      record.provenance!=="FIXTURE" || typeof record.value!=="number" || !Number.isFinite(record.value))
    return null;
  if(id.endsWith(".soc")&&(record.value<0||record.value>100))return null;
  return record.value;
}

export function formatTestNumber(id:TestDataId, value:number|null, showUnit=true):string {
  const [precision,unit]=FORMATS[id];
  return value===null?"—":value.toFixed(precision)+(showUnit?unit:"");
}
export function testText(id:TestDataId, record:DataRecord|null|undefined, showUnit=true):string {
  const value=testNumber(id,record);
  return value===null?"—":formatTestNumber(id,value,showUnit)+" · TEST";
}
