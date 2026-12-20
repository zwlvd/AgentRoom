const assert = require("node:assert/strict");
const check = require("../agentroom/agentroom-collab/guard.js");
const session = "12345678-1234-4000-8000-000000000000";
const delivery = "ab".repeat(16);
const prompt = "[AgentRoom AR-" + delivery + "] hello";
const job = { client: "cursor", session, delivery, prompt, workspace: "F:\\lab", instance: "F:/test/Cursor.exe" };
const tree = [
  "20 pane (选项卡面板) Test ID: tabpanel-project-conversations-" + session,
  "30 text (文本) On lab",
  "31 button (按钮) This PC environment",
  "40 text field (编辑) (settable, string) Prompt Description: Send follow-up Value: ",
].join("\n");
const snapshot = (tree) => ({window:{app:"process:F:\\test\\Cursor.exe",title:"Cursor Agents"},
    accessibility:{tree, focused_element:"40 text field"}});
assert.equal(check(job, snapshot(tree)).input, 40);
const ready = tree.replace(" Description: Send follow-up","") + prompt;
assert.equal(check(job, snapshot(ready),true).filled, true);
for (const changed of [tree+"my draft", tree.replace(session,session+"1"), tree.replace("On lab","On lab2"),
                        tree.replace("This PC","Other"), tree+"\n21 window (对话框)", tree+"\nStop generating",
                        tree+"\n"+tree]) assert.throws(()=>check(job,snapshot(changed)));
assert.throws(()=>check(job,snapshot(ready+"!"),true));
const ag = {...job,client:"antigravity",instance:"11111111-1111-4111-8111-999999999999"};
const agTree = "12 document (文档) Maple - lab - Antigravity Value: http://127.0.0.1:5000/c/" + session +
  "?project=" + ag.instance + " ID: RootWebArea\n21 combo box (组合框) (settable, string) Message input\nAsk anything, @ to mention, / for actions";
const view = {window:{app:"process:C:\\apps\\Antigravity.exe"},accessibility:{tree:agTree,focused_element:"Message input"}};
assert.equal(check(ag,view).input,21);
assert.throws(()=>check({...ag,instance:"other"},view));
assert.throws(()=>check({...ag,session:ag.instance},view));
assert.throws(()=>check(ag,{...view,accessibility:{tree:agTree.replace("Message input","Message input Value: draft")}}));
console.log("Desktop guard: matching and mismatched UUIDs, projects, windows, drafts and prompts passed");
