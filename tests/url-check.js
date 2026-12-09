// Cek skema URL konten: `node tests/url-check.js` (tanpa dependency).
// Blok gambar hanya boleh memakai http(s), data:image raster, atau path relatif.
// Skema lain (javascript:, vbscript:, data:text/html, //host) tidak boleh masuk href/src.
const {boot}=require("./xss-check.js");

const bad=[
  "javascript:alert(1)",
  " JavaScript:alert(1)",
  "java\tscript:alert(1)",
  "java\nscript:alert(1)",
  "\u0001javascript:alert(1)",
  "vbscript:msgbox(1)",
  "data:text/html,<script>alert(1)</script>",
  "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
  "//evil.example/x.png",
  "\\\\evil.example/x.png",
  "file:///etc/passwd"
];
const good=[
  "https://example.com/a.png",
  "http://example.com/b.png",
  "assets/c.png",
  "/assets/d.png",
  "data:image/png;base64,iVBORw0KGgo="
];
const blocks=[...bad,...good].map((src,i)=>({type:"image",src,label:"img"+i}));
const data={meta:{},categories:["c"],paths:[],glossary:[],sources:[],cheatsheets:[],
  sessions:[{id:"s1",day:1,number:1,title:"S",category:"c",topics:[{id:"t1",title:"T",blocks,children:[]}]}]};

const app=boot(data);
app.unlock();
app.visit("#/session/s1");
app.visit("#/session/s1/t1");
const html=app.html.join("\n");
const attrs=[...html.matchAll(/(?:href|src)="([^"]*)"/g)].map(m=>m[1].replace(/&amp;/g,"&"));

const fails=[];
for(const v of attrs){
  const c=v.replace(/[\u0000- \u007f]+/g,"");
  if(/^(javascript|vbscript|file):/i.test(c)||/^data:(?!image\/(png|jpe?g|gif|webp|avif);base64,)/i.test(c)||/^[\\/]{2}/.test(c))fails.push(v);
}
const missing=good.filter(g=>!attrs.includes(g));
if(fails.length||missing.length){
  console.error("GAGAL\n  URL berbahaya lolos:",fails.join(" | ")||"-","\n  URL aman hilang:",missing.join(" | ")||"-");
  process.exit(1);
}
const rejected=(html.match(/Alamat gambar tidak valid/g)||[]).length;
console.log(`OK: ${good.length} URL aman dirender, ${bad.length} URL berbahaya ditolak (${rejected} placeholder).`);
