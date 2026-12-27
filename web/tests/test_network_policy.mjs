import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const ruleSource=readFileSync(new URL("../../deployment/polkit/50-yorik-network.rules",import.meta.url),"utf8");
let rule;
vm.runInNewContext(ruleSource,{polkit:{addRule:r=>{rule=r;},Result:{YES:"YES"}}});
const subject={user:"yorik-sch",system_unit:"yorik-sch.service",no_new_privileges:true};
function evaluate(unit,verb="start",s=subject,id="org.freedesktop.systemd1.manage-units"){
  return rule({id,lookup:key=>({unit,verb})[key]},s);
}
test("fixed permitted network worker units",()=>{
  for(const name of ["development","standalone","office"])assert.equal(evaluate("yorik-network-switch@"+name+".service"),"YES");
  assert.equal(evaluate("yorik-network-confirm@9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed.service"),"YES");
});
test("deny all other units, verbs and subjects",()=>{
  for(const name of ["yorik-network-rollback.service","yorik-web.service","ssh.service","yorik-network-switch@arbitrary.service","yorik-network-confirm@oops.service","yorik-network-confirm@9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed.service.extra"])
    assert.notEqual(evaluate(name),"YES");
  const unit="yorik-network-switch@standalone.service";
  for(const verb of ["stop","restart","reload","enable"])assert.notEqual(evaluate(unit,verb),"YES");
  for(const s of [{...subject,user:"root"},{...subject,user:"yorik-web",system_unit:"yorik-web.service"},{...subject,user:"yorick",system_unit:"yorik-web.service"},{...subject,system_unit:"ssh.service"},{...subject,no_new_privileges:false}])
    assert.notEqual(evaluate(unit,"start",s),"YES");
  assert.notEqual(evaluate(unit,"start",subject,"org.freedesktop.systemd1.manage-unit-files"),"YES");
});
