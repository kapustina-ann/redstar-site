// Run the actual builder against a disposable copy. No changes in the checkout.
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {spawnSync}=require('node:child_process');
const assert=require('node:assert/strict');
const entries=require('../build/entries.json');
const pages=require('../build/pages.json');
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'redstar-assets-'));
const at=name=>path.join(dir,name);
const read=name=>fs.readFileSync(at(name),'utf8');
const manifest=()=>JSON.parse(read('assets/dist/manifest.json'));
function run(check=false, shouldPass=true) {
  const cmd=spawnSync(process.execPath,['build/site.cjs',...(check?['--check']:[])],{
    cwd:dir,encoding:'utf8',env:{...process.env,NODE_PATH:path.resolve('node_modules')}
  });
  assert.equal(cmd.status,shouldPass?0:1,cmd.stderr||cmd.stdout);
  if (!shouldPass) assert.match(cmd.stderr,/Stale:/);
  return cmd.stdout;
}
try {
  for (const f of fs.readdirSync('.')) {
    if (f.endsWith('.html') || ['assets','glass','_fragments','build'].includes(f))
      fs.cpSync(f,at(f),{recursive:true});
  }
  run(true);
  const old=manifest(), html=Object.fromEntries(Object.keys(pages).map(f=>[f,read(f)]));
  assert.match(run(),/, 0 changed/);
  assert.match(run(),/, 0 changed/);
  assert.deepEqual(manifest(),old);
  const file='assets/reviews.js', original=read(file);
  fs.appendFileSync(at(file),'\nwindow.__isolatedBuildTest = true;\n');
  run(true,false);
  assert.deepEqual(manifest(),old);
  run();
  run(true);
  const current=manifest();
  const affected=Object.keys(entries).filter(k=>entries[k].includes('reviews.js'));
  assert(affected.length>0);
  assert.deepEqual(Object.keys(old).filter(k=>old[k]!==current[k]),affected);
  for(const [f,source] of Object.entries(html)){
    let wanted=source;
    for(const k of affected) wanted=wanted.replaceAll(old[k],current[k]);
    assert.equal(read(f),wanted,f);
  }
  fs.writeFileSync(at(file),original);
  run();
  run(true);
  assert.deepEqual(manifest(),old);
  for(const [f,source] of Object.entries(html)) assert.equal(read(f),source,f);
  console.log('PASS repeat, stale check, isolated change, restore:',affected);
} finally {
  if(path.dirname(dir)===path.resolve(os.tmpdir()) && path.basename(dir).startsWith('redstar-assets-'))
    fs.rmSync(dir,{recursive:true,force:true});
}
