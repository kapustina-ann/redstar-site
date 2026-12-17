const fs = require('node:fs');
const path = require('node:path').posix;
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {transformSync} = require('esbuild');
const {minify} = require('terser');
const {parse} = require('parse5');
const entries = require('./entries.json');
const pages = require('./pages.json');
const vendor = require('./vendor.json');

const check = process.argv.includes('--check');
const dist = 'assets/dist/';
const files = new Map();
const manifest = {};
const read = f => fs.readFileSync(f, 'utf8');
const hash = data => createHash('sha256').update(data).digest('hex').slice(0,12);
const exists = f => files.has(f) || fs.statSync(f,{throwIfNoEntry:false})?.isFile();
const modules = new Map();

function local(url, file) {
  if (!url || /^(?:[a-z]+:|\/\/|#)/i.test(url)) return;
  const name = decodeURIComponent(new URL(url,'https://local/'+file).pathname.slice(1));
  assert(exists(name) || exists((name || 'index')+'.html'), file+' missing '+name);
  return name;
}
function cssUrls(code, file, rebase=false) {
  return code.replace(/url\(\s*(['"]?)([^'")]+)\1\s*\)/gi,(all,q,url)=>{
    const target = local(url.trim(),file);
    if (!target || !rebase || url.startsWith('/')) return all;
    return 'url("'+path.relative(dist,target)+url.slice(url.split(/[?#]/)[0].length)+'")';
  });
}
async function compile(name) {
  if (modules.has(name)) return modules.get(name);
  const file='assets/'+name;
  let code=read(file).replace(/\r\n?/g,'\n');
  if (name.endsWith('.js')) {
    assert(!/assets\/[\w./-]+\.(js|css)\b/.test(code),file+' unmanaged loader');
    code=(await minify(code,{compress:false,mangle:false,
      format:{comments:/^!|@preserve|@license|@cc_on|copyright|licen[cs]e|SPDX/i}})).code;
  } else {
    assert(!/@import\b/i.test(code),file+' register CSS imports as modules');
    code=cssUrls(code,file,true).replace(/\/\*[\s\S]*?\*\//g,comment=>
      /copyright|licen[cs]e|@preserve|SPDX/i.test(comment) && !comment.startsWith('/*!') ? '/*!'+comment.slice(2) : comment);
    const result=transformSync(code,{loader:'css',sourcefile:file,legalComments:'inline',
      minifyWhitespace:true,logLevel:'silent'});
    assert(!result.warnings.length,file+' '+result.warnings.map(x=>x.text));
    code=result.code.trimEnd();
  }
  modules.set(name,code);
  return code;
}

function inspect(html,file) {
  const base=file.startsWith('_fragments/')?'index.html':file;
  const actual=[], order=[], seen=new Set(), hints=new Set();
  function visit(n, fallback=false) {
    const a=Object.fromEntries((n.attrs||[]).map(x=>[x.name,x.value]));
    const tag=n.tagName;
    if (tag==='base') {
      assert(file==='404.html' && a.href==='/redstar-site/',file+' unexpected base');
      return;
    }
    if (a.style) cssUrls(a.style,base);
    if (tag==='style') cssUrls(n.childNodes[0]?.value||'',base);
    for(const key of ['src','poster','data-original','data-src','data-bg-img-url','href','xlink:href','data-srcset','srcset']) {
      if (!a[key]) continue;
      const urls=key.endsWith('srcset')?a[key].split(',').map(x=>x.trim().split(/\s/)[0]):[a[key]];
      for(const url of urls) {
        const name=local(url,base);
        if (!name || !/\.(js|css)$/i.test(name)) continue;
        const id=path.basename(name);
        assert(manifest[id] && url.endsWith(manifest[id]),file+' unregistered '+url);
        const preload=['preload','modulepreload'].includes(a.rel);
        if (preload) {
          assert(!hints.has(id),file+' duplicate preload '+id);
          hints.add(id);
          continue;
        }
        actual.push(id);
        if (id.endsWith('.css')) {
          assert(tag==='link' && a.rel==='stylesheet',file+' stylesheet '+id);
          const lazy=id==='8004c4ed69143b0d.css' && !fallback;
          assert((a.media||'all')===(lazy?'print':'all') && (!lazy||a.onload==="this.media='all';"),file+' media '+id);
        } else {
          assert(tag==='script' && !a.type,file+' script '+id);
          if(vendor.includes(id)) {
            const mode={'19ff6da6807b47ad.js':'nomodule','0f598fdea2aba770.js':'','bbad1345a3a8ea45.js':'defer'}[id] ?? 'async';
            assert.equal(['async','defer','nomodule'].filter(k=>k in a).join(),mode,file+' vendor '+id);
          }
        }
        if (fallback && id==='8004c4ed69143b0d.css' && seen.has(id)) continue;
        if (entries[id] && tag==='script') {
          assert(!('nomodule' in a) && !('async' in a) && ('defer' in a)===['home-headings.min.js','seo-reasons.min.js'].includes(id) && !a.type,file+' script attributes '+id);
        }
        for(const m of entries[id]||[id]) {
          assert(!seen.has(m),file+' duplicate '+m);
          seen.add(m);
          order.push(m);
        }
      }
    }
    for(const child of n.childNodes||[]) visit(child,fallback||tag==='noscript');
    if(n.content) visit(n.content,fallback);
  }
  visit(parse(html,{scriptingEnabled:false}));
  const delayed='9dde7ba1ebb5c62d.js';
  assert.deepEqual(actual,(pages[file]||[]).filter(id=>id!==delayed),file+' actual tags');
  if(pages[file]?.includes(delayed)) {
    assert(html.includes("'script','"+(file.startsWith('glass/')?'../':'')+manifest[delayed]+"');},2000)"),file+' delayed script');
  }
  for(const id of hints) assert((pages[file]||[]).includes(id),file+' unused preload '+id);
  for(const [a,b] of [['leads-config.js','leads.js'],['phone-mask.js','leads.js'],['site-scale.css','mobile.css'],['mobile.css','qa-fixes.css']]) {
    if (seen.has(b) && (seen.has(a)||a==='leads-config.js'))
      assert(order.indexOf(a)>=0 && order.indexOf(a)<order.indexOf(b),file+' '+a+' before '+b);
  }
}

async function main(){
  for(const [name,inputs] of Object.entries(entries)){
    const ext=path.extname(name);
    assert(/^[\w-]+\.min\.(js|css)$/.test(name) && inputs.length && inputs.every(x=>path.extname(x)===ext));
    const data=(await Promise.all(inputs.map(compile))).join(ext==='.js'?'\n;\n':'\n')+'\n';
    files.set(dist+name,data);
    manifest[name]=dist+name+'?v='+hash(data);
    if(ext==='.css') cssUrls(data,dist+name);
  }
  for(const id of vendor){
    const file='assets/support-source/'+id;
    if(id.endsWith('.css')) cssUrls(read(file),file);
    manifest[id]=file+'?v='+hash(fs.readFileSync(file));
  }
  files.set(dist+'manifest.json',JSON.stringify(manifest,null,2)+'\n');
  const used=new Set();
  const inputs=fs.globSync('**/*.html',{exclude:['node_modules/**','.git/**']})
    .map(f=>f.replaceAll('\\','/')).sort();
  for(const file of Object.keys(pages)) assert(inputs.includes(file),'Missing '+file);
  for(const file of inputs){
    const order=[];
    const html=read(file).replace(/assets\/[\w./-]+\.(?:css|js)\b(?:\?[^"'\s<>)]*)?/g,(url,i,src)=>{
      const id=path.basename(url.split('?')[0]);
      const target=manifest[id];
      assert(target && target.split('?')[0]===url.split('?')[0],file+' bypass '+url);
      const tag=src.slice(src.lastIndexOf('<',i),src.indexOf('>',i)+1);
      if(!/\brel=["'](?:module)?preload["']/.test(tag)) order.push(id);
      used.add(id);
      return target;
    });
    assert.deepEqual(order,pages[file]||[],file+' entry order');
    inspect(html,file);
    files.set(file,html);
  }
  for(const id in manifest) assert(used.has(id),'Unused '+id);
  const stale=fs.existsSync(dist)?fs.readdirSync(dist).filter(f=>!files.has(dist+f)):[];
  assert(!stale.length,'Unregistered output '+stale);
  const changed=[...files].filter(([f,data])=>!fs.existsSync(f)||read(f)!==data);
  if(check) assert(!changed.length,'Stale: '+changed.map(([f])=>f).join(', '));
  else {
    fs.mkdirSync(dist,{recursive:true});
    for(const [file,data] of changed) fs.writeFileSync(file,data);
  }
  console.log(inputs.length+' HTML, '+Object.keys(entries).length+' bundles, '+vendor.length+' vendor, '+changed.length+' changed');
}
main().catch(e=>{console.error(e.message);process.exitCode=1});
