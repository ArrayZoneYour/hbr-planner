"use strict";
const $=id=>document.getElementById(id);
// Resolve beside this script even when opening a prepared copy under local/.
const iconRoot=location.protocol==="file:"&&!location.hostname&&document.currentScript.src.startsWith("file:///")
  ?new URL("./local/icons/",document.currentScript.src):null;
function addPortrait(node,card){
  const name=card.raw.image;
  if(!iconRoot||typeof name!=="string"||!/^[A-Za-z0-9][A-Za-z0-9_]{0,95}_R[0-9]{1,2}[a-z]?_Thumbnail\.webp$/.test(name))return;
  const picture=el("img");
  picture.alt="";
  picture.title=card.style;
  picture.loading="lazy";
  picture.className="portrait";
  picture.addEventListener("error",()=>picture.remove(),{once:true});
  picture.src=new URL(name,iconRoot).href;
  node.prepend(picture);
}
const groups={ring:"戒指",earring:"耳环",bracelet:"手环",necklace:"项链",soul:"魂",charm:"吊饰",orb:"宝玉",chip:"芯片",module:"增幅器"};
const caps={SS:4,SSR:4,S:10,A:20};
const fresh=()=>({characters:{},styles:{},equipment:{},squad_sync:{},skill_state:{},orb_activation:{}});
let account=fresh(), tables={}, cards=[], gear=[], selected=null, page="cards", dirty=false;
function el(tag,content){
  const node=document.createElement(tag);
  if(content!=null)node.textContent=String(content);
  return node;
}
function notify(msg,error=false){
  $("notice").textContent=msg;
  $("notice").classList.toggle("error",error);
}
function count(){
  const n=Object.values(account.styles).filter(v=>v.owned).length;
  const total=Object.values(account.equipment).flat().reduce((s,e)=>s+e.quantity,0);
  $("summary").textContent="已持有 "+n+" 个风格 · 已录 "+total+" 件装备";
  $("save").disabled=!n;
}
function change(){
  dirty=true;
  count();
  notify("更改在当前页面。关页前请导出账号。");
}
function opt(value,title){
  const node=el("option",title);
  node.value=value;
  return node;
}
function select(name,items,initial,handler){
  const node=el("select");
  node.setAttribute("aria-label",name);
  node.append(opt("","未填"),...items.map(([k,v])=>opt(k,v)));
  node.value=initial??"";
  node.onchange=()=>{handler(node.value);change()};
  return node;
}
function yn(name,rec,k){
  return select(name,[[1,"已解锁"],[0,"未解锁"]],rec[k]==null?"":Number(rec[k]),v=>{
    if(v==="")delete rec[k];else rec[k]=v==="1";
  });
}
function number(name,value,lo,hi,handler){
  const node=el("input");
  Object.assign(node,{type:"number",min:lo,max:hi,step:1,value:value??"",placeholder:"—"});
  node.setAttribute("aria-label",name);
  node.addEventListener("change",()=>{
    const n=node.value===""?null:Number(node.value);
    if(!node.validity.valid||(n!==null&&(!Number.isInteger(n)||n<lo||n>hi))){
      node.value=value??"";
      notify(name+" 请输入 "+lo+" 至 "+hi+" 的整数。",true);
      return;
    }
    value=n;
    handler(n);
    change();
  });
  return node;
}
function field(parent,name,input){
  const node=el("label",name);
  node.append(input);
  parent.append(node);
}
function setValue(record,key,v){
  if(v==null)delete record[key];else record[key]=v;
}
function cell(tr,child,title){
  const td=el("td");
  td.append(child);
  if(title)td.dataset.label=title;
  tr.append(td);
  return td;
}
function keyOK(s){
  return typeof s==="string"&&/^[A-Za-z0-9_][A-Za-z0-9_.@-]{0,115}$/.test(s)&&!s.includes("..")&&!Object.hasOwn(Object.prototype,s);
}
function getSkills(row){
  return row.skills.map(s=>{
    const unit={Sp:"SP",Ep:"EP",Token:"令牌"}[s.consume_type];
    let cost=s.passive?"被动":!unit||s.sp_cost<0?"条件消耗":s.sp_cost+" "+unit;
    if(s.consume_type==="Sp"&&s.sp_cost===-1&&s.parts?.some(p=>p.skill_type==="AttackBySp"))cost="全部 SP";
    return (tables.zhTW?.skill?.name?.[s.label]||s.name)+" · "+cost;
  });
}
function focusCard(card){
  selected=card.id;
  document.querySelectorAll("#list tr").forEach(tr=>tr.classList.toggle("current",tr.dataset.key===selected));
  const box=$("detail");
  box.replaceChildren(el("h2",card.name),el("p",card.style));
  addPortrait(box,card);
  const info=account.characters[card.char]??{};
  for(const [k,title,min,max] of [["level","角色等级",1,200],["reincarnation","转生次数",0,20],["title_rank","称号等级",1,15]]){
    field(box,title,number(title,info[k],min,max,v=>{
      setValue(info,k,v);
      account.characters[card.char]=info;
    }));
  }
  field(box,"大师技能",yn("大师技能",account.skill_state,card.char+"|master"));
  const rec=account.styles[card.id];
  if(rec?.owned){
    const sk=card.id+"|slots";
    field(box,"可用技能格",number("可用技能格",account.skill_state[sk],1,12,v=>setValue(account.skill_state,sk,v)));
    field(box,"宝珠强化",yn("宝珠强化",rec,"orb_complete"));
    const flat=rec.latent_levels!==undefined;
    const prop=flat?"latent_levels":"latent_nodes";
    const fold=el("details");
    fold.append(el("summary",flat?"潜能 · 旧存档的属性加值":"潜能 · 游戏内等级"));
    fold.append(el("p",flat?"直接填写属性增量，不再乘二。":"每级增加 2 点基础值。未确认的属性留空。"));
    for(const [key,title] of Object.entries({str:"力量",dex:"灵巧",con:"体力",spr:"精神",wis:"智力",luk:"运气"})){
      field(fold,title,number("潜能"+title,rec[prop]?.[key],0,flat?100:15,v=>{
        const levels=rec[prop]??={};
        setValue(levels,key,v);
        if(!Object.keys(levels).length)delete rec[prop];
      }));
    }
    box.append(fold);
    const orbList=(tables.accessories||[]).filter(item=>/^Acc\.Orb/.test(item.label)&&item.skill?.length);
    if(orbList.length){
      const orbs=el("details");
      orbs.append(el("summary","已习得的宝玉技能"),el("p","按角色登记。未习得的技能需要实际装备宝玉。"));
      for(const item of orbList){
        const name=item.skill.map(s=>tables.zhTW?.skill?.name?.[s.label]||s.name).join("、");
        const key=card.char+"|"+item.label;
        field(orbs,name,select(name,[[1,"已习得"],[0,"未习得"]],account.orb_activation[key]==null?"":Number(account.orb_activation[key]),
          v=>setValue(account.orb_activation,key,v===""?null:v==="1")));
      }
      box.append(orbs);
    }
  }
  box.append(el("h3","风格自带技能"));
  for(const line of getSkills(card.raw))box.append(el("p",line));
  box.append(el("p","此处显示基础消耗，实际以技能条件为准。"));
}
function rowCard(card){
  const rec=account.styles[card.id]??{owned:false}, tr=el("tr");
  tr.dataset.key=card.id;
  tr.classList.toggle("current",selected===card.id);
  const tick=el("input");
  tick.type="checkbox";
  tick.checked=rec.owned;
  tick.setAttribute("aria-label","持有 "+card.name+" "+card.style);
  cell(tr,tick);
  const who=el("button",card.name);
  addPortrait(who,card);
  who.onclick=()=>{
    focusCard(card);
    if(matchMedia("(max-width:920px)").matches)$("detail").scrollIntoView({block:"nearest"});
  };
  who.append(el("small",card.team+" · "+card.id));
  cell(tr,who);
  cell(tr,el("b",card.tier)).append(card.style);
  const lb=number(card.id+" 突破",rec.breakthrough,0,caps[card.tier],v=>setValue(rec,"breakthrough",v));
  const lv=number(card.id+" 风格等级",rec.style_level,0,200,v=>setValue(rec,"style_level",v));
  const bloom=yn(card.id+" 开花",rec,"blossomed");
  cell(tr,lb,"突破");
  cell(tr,lv,"风格等级");
  cell(tr,bloom,"开花");
  function refresh(){for(const node of [lb,lv,bloom])node.disabled=!rec.owned}
  refresh();
  tick.onchange=()=>{
    rec.owned=tick.checked;
    account.styles[card.id]=rec;
    change();
    refresh();
    focusCard(card);
    if(!tick.checked&&$("own").checked)render();
  };
  return tr;
}
function copies(item){
  const buckets=item.group==="chip"?["chip","module"]:[item.group];
  return buckets.flatMap(group=>account.equipment[group]||[]).filter(x=>x.item_id===item.id);
}
const socketStats={str:"力量",dex:"灵巧",con:"体力",spr:"精神",wis:"智力",luk:"运气",dp:"DP",hp:"HP",critical_rate:"暴击率"};
const gemGroups=new Set(["ring","earring","bracelet","necklace","soul"]);
function validGem(g,legacy=false){
  if(!g||!["open","pending","locked"].includes(g.state)||Object.keys(g).some(k=>!["state","stat","value"].includes(k)))return false;
  if(g.stat==null)return g.state!=="open"&&g.value==null;
  if(typeof g.stat!=="string"||!Object.hasOwn(socketStats,g.stat))return false;
  if(g.value==null)return g.state!=="open";
  if(g.stat==="critical_rate")return Number.isFinite(g.value)&&g.value>0&&g.value<=100;
  const big=g.stat==="dp"||g.stat==="hp";
  return Number.isInteger(g.value)&&g.value>=(legacy&&!big?0:1)&&g.value<=(big?999:3);
}
function gemText(g){
  if(!g)return "未登记";
  const stat=g.stat?socketStats[g.stat]+(g.value==null?"":" +"+g.value+(g.stat==="critical_rate"?"%":"")):"";
  return g.state==="open"?stat:((g.state==="locked"?"锁定":"待核")+(stat?" · "+stat:""));
}
function attributes(raw,row){
  const names={Power:"力",Dexterity:"巧",Toughness:"体",Spirit:"精",Wisdom:"智",Luck:"运",Dp:"DP",Hp:"HP",Sp:"SP"};
  const picked=(row.rolls||[]).map((id,i)=>raw.rng_eff?.[i]?.[id]);
  const parts=[];
  for(const e of [...(raw.effects||[]),...picked]){
    if(e&&Object.hasOwn(names,e.type)&&["RealNumber","Addition"].includes(e.value_type)&&!e.condition&&Number.isFinite(e.value?.[0]))
      parts.push(names[e.type]+" "+e.value[0]);
  }
  if(picked.some(x=>!x)||picked.length!==(raw.rng_eff||[]).length)parts.push("随机属性待核");
  if(row.soul_level!=null)parts.push("魂 Lv."+row.soul_level);
  return parts.join("　");
}
function editGem(item,row,ref,pos){
  const old=row.options?.[pos],doc=el("dialog"),form=el("form");
  doc.className="gear-dialog";
  doc.setAttribute("aria-label","更正单孔");
  const state=el("select"),stat=el("select"),value=el("input");
  state.append(opt("open","已开孔"),opt("pending","待核"),opt("locked","锁定"));
  state.value=old?.state||"open";
  stat.append(opt("","选择属性"),...Object.entries(socketStats).map(([k,v])=>opt(k,v)));
  stat.value=old?.stat||"";
  value.type="number";value.step="any";value.value=old?.value??"";
  const hint=el("p"),err=el("p");
  err.setAttribute("role","alert");err.className="error";
  form.append(el("h2",item.name+" · 第 "+(pos+1)+" 孔"),el("p",attributes(item.raw,row)));
  field(form,"状态",state);field(form,"属性",stat);field(form,"数值",value);
  function refresh(){
    const big=stat.value==="hp"||stat.value==="dp",rate=stat.value==="critical_rate";
    hint.textContent=rate?"按百分比填写，0.4 代表 0.4%。":big?"填写实际整数，范围 1 至 999。":"力量、灵巧等六维属性填 1 至 3。";
    value.placeholder=rate?"百分比":"整数";
    err.textContent="";
  }
  stat.onchange=state.onchange=refresh;refresh();
  const cancel=el("button","取消"),apply=el("button","应用到此孔");
  cancel.type="button";cancel.onclick=()=>doc.close();
  apply.type="submit";apply.className="primary";
  const buttons=el("div");buttons.append(cancel,apply);form.append(hint,err,buttons);
  form.onsubmit=e=>{
    e.preventDefault();
    const next={...old,state:state.value};
    setValue(next,"stat",stat.value||null);
    setValue(next,"value",value.value===""?null:value.valueAsNumber);
    if(!validGem(next)){err.textContent="请核对属性和数值。未确认的孔可留空并选待核。";return}
    if(!copies(item).includes(row)||row.quantity!==1||(row.count_status??"exact")!=="exact"){
      err.textContent="库存已变化，请取消并重新选择实物。";return;
    }
    (row.options??=[])[pos]=next;
    doc.close();change();render();
    document.getElementById(ref+"-"+pos)?.focus({preventScroll:true});
  };
  doc.onclose=()=>doc.remove();
  doc.append(form);document.body.append(doc);doc.showModal();
}
function socketStrip(item,row,ref){
  const line=el("div");
  line.className="socket-strip";
  if(!gemGroups.has(item.group))return line;
  if(!row||!row.quantity&&!row.options?.length)return line;
  const single=(row.count_status??"exact")==="exact"&&row.quantity===1;
  const gems=row.options||[];
  for(let i=0;i<Math.max(3,gems.length);i++){
    const gem=gems[i],editable=single&&i<=gems.length;
    const label=gemText(gem),node=el(editable?"button":"span",label);
    if(editable){
      node.type="button";node.id=ref+"-"+i;
      node.setAttribute("aria-label",[item.name,attributes(item.raw,row),"第 "+(i+1)+" 孔",label].join(" "));
      node.onclick=()=>editGem(item,row,ref,i);
    }
    if(gem?.state==="open")node.className="filled";
    line.append(node);
  }
  if(!single)line.append(el("small","请先按件登记"));
  return line;
}
function rowItem(item){
  const instances=copies(item),body=document.createDocumentFragment();
  const list=$("own").checked?instances.filter(x=>x.quantity>0||x.count_status==="unknown"):instances;
  for(const original of list.length?list:[null]){
    const tr=el("tr");
    let row=original;
    const itemCell=cell(tr,el("strong",item.name));
    if(!$("group").value)itemCell.append(el("small",groups[item.group]));
    const base=cell(tr,el("div")),gems=cell(tr,el("div"));
    function detail(){
      const ref=row&&gemGroups.has(item.group)?item.group+"/"+(account.equipment[item.group].indexOf(row)+1):"";
      tr.dataset.ref=ref;
      const stats=attributes(item.raw,row||{}).split("　").filter(Boolean);
      base.replaceChildren(...stats.map(v=>el("span",v)));
      gems.replaceChildren(socketStrip(item,row,ref));
    }
    detail();
    if(instances.length>1||row&&(row.options||row.rolls||row.soul_level!=null||(row.count_status??"exact")!=="exact")){
      const display=row.count_status==="unknown"?"待核":(row.count_status==="at_least"?"≥ ":"")+row.quantity;
      cell(tr,el("span",display));
    }else{
      cell(tr,number(item.name+" 数量",row?.quantity??0,0,99999,v=>{
        if(!row){
          row={item_id:item.id,quantity:0};
          (account.equipment[item.group]??=[]).push(row);
        }
        row.quantity=v??0;
        detail();
      }));
    }
    body.append(tr);
  }
  return body;
}
function render(){
  if(page==="squad")return;
  const q=$("find").value.trim().toLowerCase(),cat=$("group").value,own=$("own").checked;
  const people=page==="cards";
  const rows=(people?cards:gear).filter(c=>
    (!cat||c.group===cat)&&(!q||c.search.includes(q))&&(!own||(people?account.styles[c.id]?.owned:copies(c).some(x=>x.quantity>0||x.count_status==="unknown"))));
  const container=$(people?"list":"items");
  container.replaceChildren(...rows.map(people?rowCard:rowItem));
  $("matches").textContent=(rows.length?container.childElementCount:0)+" 条";
  if(!rows.length){
    const tr=el("tr");
    cell(tr,el("p",people?"换个关键词或选择全部部队。":"没有匹配的装备，请确认已选择相应原表。")).colSpan=people?6:4;
    container.append(tr);
  }
  if(people&&!rows.some(c=>c.id===selected)){
    selected=null;
    $("detail").replaceChildren(el("h2","角色养成"),el("p","点角色名，填写等级和解锁情况。"));
  }
}
function tab(name){
  const people=name==="cards";
  page=name;
  for(const btn of document.querySelectorAll("[data-tab]")){
    const active=btn.dataset.tab===name;
    btn.setAttribute("aria-pressed",String(active));
    $(btn.dataset.tab).hidden=!active;
  }
  $("filter").hidden=name==="squad";
  $("find").value="";
  $("find").placeholder=people?"搜索角色、风格或技能":"搜索装备名称";
  $("own").checked=name==="gear"&&gear.some(c=>copies(c).some(x=>x.quantity>0));
  $("group").replaceChildren(opt("",people?"全部部队":"全部类别"));
  const categories=new Set((people?cards:gear).map(c=>c.group));
  for(const k of (people?categories:Object.keys(groups).filter(k=>categories.has(k))))$("group").append(opt(k,people?k:groups[k]));
  $("levels").replaceChildren();
  for(const team of ["30G","31B","31C","31F"]){
    field($("levels"),team,select(team,[[1,"Lv.1"],[2,"Lv.2"],[3,"Lv.3"]],account.squad_sync[team],
      v=>setValue(account.squad_sync,team,v?Number(v):null)));
  }
  count();
  render();
}
function inventory(t,save=account){
  const rows=[];
  for(const [file,slot] of [["boosters","module"],["chips","chip"],["accessories",null]]){
    for(const v of t[file]||[]){
      if(!keyOK(v.label))throw Error("装备标识不合法");
      const kind=slot||v.label.split(".")[1]?.match(/^(Ring|Earring|Necklace|Bracelet|C?Orb|Soul|Charm)/)?.[0].toLowerCase();
      const group=kind==="corb"?"orb":kind;
      if(!group||!Object.hasOwn(groups,group))continue;
      const [groupKey,nameKey]={
        boosters:["seraphbooster","boostername"],
        chips:["seraphsphere","spherename"],
        accessories:["accessory","name"]
      }[file];
      const oldKey=({boosters:"booster",chips:"chip",accessories:"accessory"})[file];
      const name=t.zhTW?.[groupKey]?.[nameKey]?.[v.label]||t.zhTW?.[oldKey]?.name?.[v.label]||v.name;
      function add(id,title){
        rows.push({group,id,raw:v,name:title,search:[id,title,v.name].join(" ").toLowerCase()});
      }
      if(group!=="charm"){add(v.label,name);continue}
      const fixed=v.effects||[],variants=v.rng_eff||[];
      if(variants.length?(variants.length!==1||fixed.length):fixed.length!==1)throw Error("吊饰词条结构未知");
      const choices=variants[0]||fixed,used=new Set();
      const types=["Power","Dexterity","Toughness","Spirit","Wisdom","Luck"];
      if(!choices.length)throw Error("吊饰缺少属性");
      for(const effect of choices){
        const amount=effect.value?.[0];
        if(!types.includes(effect.type)||effect.type!==choices[0].type||effect.condition||
           effect.value_type!=="RealNumber"||!Number.isInteger(amount)||amount<0||used.has(amount))throw Error("吊饰属性或数值未知");
        used.add(amount);
        add(v.label+"@"+amount,name+" ＋"+amount);
      }
      if((save.equipment.charm||[]).some(i=>i.item_id===v.label))add(v.label,name+"（未分属性值）");
    }
  }
  return rows;
}
function shape(t){
  if(!Array.isArray(t.styles)||!t.styles.length)throw Error("请选择 styles.json");
  const unique=new Set();
  return t.styles.map(r=>{
    if(!keyOK(r.label)||!keyOK(r.chara_label)||unique.has(r.label)||!Object.hasOwn(caps,r.tier)||!Array.isArray(r.skills))throw Error("风格表格式不匹配或有重复");
    unique.add(r.label);
    const c=r.chara_label,zh=t.zhTW?.character;
    const name=["lastname","middlename","firstname"].map(x=>zh?.[x]?.[c]||"").join("")||r.chara.split("—")[0].trim();
    const style=t.zhTW?.card?.name?.[r.label]||r.name;
    const search=[c,name,r.label,style,r.chara,r.name,r.role,r.team,...r.elements,...r.skills.flatMap(s=>[s.label,s.name,t.zhTW?.skill?.name?.[s.label]])].join(" ").toLowerCase();
    return {id:r.label,char:c,team:r.team,group:r.team,name,tier:r.tier,style,search,raw:r};
  });
}
// Preserve the original section order and omissions: proposals bind the serialized save.
const missingSections=new WeakMap();
function exportAccount(){
  const result={...account};
  for(const key of missingSections.get(account)||[]){
    if(!Object.keys(result[key]).length)delete result[key];
  }
  return result;
}
function checkAccount(x,available){
  if(!x?.styles||Array.isArray(x.styles)||Object.keys(x).some(k=>!Object.hasOwn(fresh(),k)))throw Error("请选择 HBR Planner 的账号文件");
  const data={...x},missing=[];
  for(const k of Object.keys(fresh())){
    if(!Object.hasOwn(data,k)){data[k]={};missing.push(k)}
    const part=data[k];
    if(!part||typeof part!=="object"||Array.isArray(part))throw Error("存档字段错误");
    for(const id of Object.keys(part)){
      if(!id.split("|").every(keyOK))throw Error("存档标识不合法");
    }
  }
  for(const [id,r] of Object.entries(data.styles)){
    if(typeof r.owned!=="boolean")throw Error("持有信息无效");
    if("latent_nodes" in r&&"latent_levels" in r)throw Error("潜能输入单位冲突");
    for(const key of ["latent_nodes","latent_levels"]){
      if(!(key in r))continue;
      if(!r[key]||typeof r[key]!=="object"||Array.isArray(r[key])||
        Object.entries(r[key]).some(([k,n])=>!["str","dex","con","spr","wis","luk"].includes(k)||
        !Number.isInteger(n)||n<0||n>(key==="latent_nodes"?15:100)))throw Error("请核对潜能数值");
    }
    if(available.length&&!available.some(v=>v.id===id))throw Error("存档包含资料表中没有的风格");
  }
  for(const [key,flag] of Object.entries(data.orb_activation)){
    if(key.split("|").length!==2||!(flag===null||typeof flag==="boolean"))throw Error("请核对宝玉技能");
  }
  for(const [key,list] of Object.entries(data.equipment)){
    if(!Object.hasOwn(groups,key)||!Array.isArray(list)||list.some(v=>!keyOK(v.item_id)||!Number.isInteger(v.quantity)||v.quantity<0||v.quantity>99999))throw Error("装备数据不合法");
    for(const row of list){
      if("options" in row&&(!Array.isArray(row.options)||!row.options.every(g=>validGem(g,true))))throw Error("请核对开孔属性和数值");
      if("rolls" in row&&(!Array.isArray(row.rolls)||!row.rolls.every(n=>Number.isInteger(n)&&n>=0&&n<=999)))throw Error("请核对装备词条编号");
    }
  }
  missingSections.set(data,missing);
  return data;
}
async function read(file){
  if(!file||file.size>48*1024*1024)throw Error("请选择 48 MB 内的 JSON");
  return JSON.parse(await file.text());
}
$("source").onchange=async event=>{
  try{
    const incoming={};
    for(const f of event.target.files){
      if(!/^(styles|zhTW|accessories|boosters|chips)\.json$/.test(f.name))continue;
      incoming[f.name.slice(0,-5)]=await read(f);
    }
    const next={...tables,...incoming};
    const newCards=shape(next),newGear=inventory(next);
    checkAccount(account,newCards);
    tables=next;cards=newCards;gear=newGear;
    $("onboard").hidden=true;$("book").hidden=false;
    selected=null;
    tab("cards");
    notify("本机已载入 "+cards.length+" 个风格、"+gear.length+" 件装备。未填写的数值保留为未知。");
  }catch(e){notify("未导入。"+e.message,true)}
  finally{event.target.value=""}
};
$("input").onchange=async event=>{
  try{
    const next=checkAccount(await read(event.target.files[0]),cards);
    if(dirty&&!confirm("当前页有未导出修改。确认用存档替换？"))return;
    gear=inventory(tables,next);
    account=next;selected=null;dirty=false;
    tab("cards");
    notify(cards.length?"已恢复本地存档。":"已读取存档，请继续选择日服资料表。");
  }catch(e){notify("未导入。"+e.message,true)}
  finally{event.target.value=""}
};
$("tables").onclick=()=>$("source").click();
$("restore").onclick=()=>$("input").click();
$("save").onclick=()=>{
  const data=JSON.stringify(exportAccount(),null,2)+"\n";
  const url=URL.createObjectURL(new Blob([data],{type:"application/json"}));
  const link=el("a");link.href=url;link.download="account.json";
  link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
  dirty=false;
  notify("已请求下载 account.json。请确认文件已保存，再关闭页面。");
};
$("find").oninput=$("group").onchange=$("own").onchange=render;
document.querySelectorAll("[data-tab]").forEach(btn=>btn.onclick=()=>tab(btn.dataset.tab));
$("question").value="帮我按我现在的角色和装备，排一下《绯染天空》日服第 108 期普通和 EX 的轴。普通先打到 300 万解锁 EX，EX 拿齐单次奖励，能冲 200 万更好。大概两小时后用，按前后排站位写清楚每一步。";
$("selectAll").onclick=()=>{$("question").focus();$("question").select()};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=true}});
const initial=$("initial");
if(initial){
  try{
    const seed=JSON.parse(initial.textContent);
    const options=shape(seed.tables);
    const snapshot=checkAccount(seed.account,options);
    const items=inventory(seed.tables,snapshot);
    tables=seed.tables;cards=options;account=snapshot;gear=items;
    $("onboard").hidden=true;$("book").hidden=false;
    tab("cards");
    notify("已载入本机副本。修改后点「导出账号」，即可用新存档重新排轴。");
  }catch(e){notify("未载入副本。"+e.message,true)}
  initial.remove();
}
