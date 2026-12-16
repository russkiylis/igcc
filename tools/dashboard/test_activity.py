"""Exercise the pure JS foreground selector without a browser or external data."""
from pathlib import Path
import shutil
import subprocess
import unittest

HERE = Path(__file__).resolve().parent


@unittest.skipUnless(shutil.which("node"), "Node.js is optional for the pure UI checks")
class Foreground(unittest.TestCase):
    def test_latest_foreground_job_on_each_machine(self):
        text = (HERE/"app.js").read_text()
        function = text[text.index("function foreground("):text.index("function node(m)")]
        cases = """
const assert = require('node:assert/strict');
const a = {machine:"arm",kind:"run",title:"Сравниваю версии",ts:9990,status:"active",origin:"current"};
const b = {...a,machine:"pc",kind:"test",title:"Проверяю стек"};
const end = {...a,kind:"result",title:"Завершено · "+a.title,status:"ok",ts:9991};
const pick = (list,m="arm")=>foreground(list,m,10000);
assert.equal(pick([b,a]),a);
assert.equal(pick([b,a],"pc"),b);
assert.equal(pick([end,b,a]),null);
assert.equal(pick([a,end,a]),a);
assert.equal(pick([{...end,title:"Сбой · "+a.title,status:"error"},a]),null);
assert.equal(pick([{...a,kind:"read"},a]),a);
assert.equal(pick([{...end,title:"Получил · другой результат"},a]),a);
assert.equal(pick([{...a,origin:"history"},{...a,ts:10012},{...a,ts:5000}]),null);
assert.equal(pick([{...a,title:"Обновляю датчик прогресса"}]),null);
assert.equal(pick([{...a,id:"a"},{...end,id:"b"}]).id,"a");
assert.equal(pick([{...end,id:"b"},{...a,id:"a"}]).id,"a");
assert.equal(pick([{...end,id:"a"},{...a,id:"a"}]),null);
assert.equal(pick([{...end,title:"Завершено · "+"а".repeat(120)},
                   {...a,title:"а".repeat(128)}]),null);
"""
        subprocess.run(["node", "-e", function + cases], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
