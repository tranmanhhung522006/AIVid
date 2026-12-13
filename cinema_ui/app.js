"use strict";
const $ = id => document.getElementById(id);
const root = "/cinema/api";
let project = null, busy = false, timer = null, dirty = false, checking = false, defaultEngine = "wan";
const isRunning = p => ["submitting", "generating", "exporting"].includes(p?.job?.state);
function say(s, error=false){$("notice").textContent=s; $("notice").className=error?"error":"";}
async function api(path, method="GET", body){
    const r=await fetch(root+path,{method,headers:{"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
    if(!r.ok){let j;try{j=await r.json()}catch{}throw Error(typeof j?.detail==="string"?j.detail:"HTTP "+r.status);}
    return r.json();
}
function el(tag, text, cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function opt(value,label){const o=el("option",label);o.value=value;return o;}
function button(name,fn,cls="secondary"){const b=el("button",name,cls);b.type="button";b.onclick=()=>action(fn);b.disabled=busy||isRunning(project);return b;}
function field(parent,label,control){const l=el("label",label);l.append(control);parent.append(l);return control;}
function change(){dirty=true;refreshSummary();}
function input(value,fn,type="text"){const e=el("input");e.type=type;e.value=value??"";e.oninput=()=>{fn(type==="number"?Number(e.value):e.value);change()};return e;}
function select(value,options,fn){const e=el("select");for(const [v,l] of options)e.append(opt(v,l));e.value=value??"";e.onchange=()=>{fn(e.value);change()};return e;}
function area(value,fn){const e=el("textarea");e.value=value??"";e.oninput=()=>{fn(e.value);change()};return e;}
function path(s=""){return "/projects/"+project.id+s;}
function mediaURL(id){return root+path("/media/"+id);}
function assets(kind){return Object.entries(project.media).filter(([,v])=>v.kind===kind).map(([id,v])=>[id,v.name+(v.duration?" · "+v.duration.toFixed(1)+"s":"")]);}
async function check(){
    if(checking)return;
    checking=true;
    const p=$("engine");p.textContent="Đang kiểm tra FFmpeg và ComfyUI...";
    try{const h=await api("/health");if(["wan","framepack"].includes(h.default_engine))defaultEngine=h.default_engine;else if(h.framepack&&!h.comfy)defaultEngine="framepack";p.replaceChildren(el("h2","Engine local"),el("p","FFmpeg: "+(h.ffmpeg?"sẵn sàng":"chưa có")+" · ComfyUI: "+(h.comfy?"đã kết nối":"chưa kết nối")+" · Wan 2.2: "+(h.wan_ready?"đã tìm thấy model":"chưa sẵn sàng")+" · FramePack: "+(h.framepack?"đã kết nối":"chưa kết nối")),
        el("p",h.devices?.map(d=>d.name+" · "+(d.vram_total/1073741824).toFixed(1)+" GB VRAM").join(" | ")||"Chưa xác minh GPU."),
        el("p",h.missing_models?.length?"Thiếu: "+h.missing_models.join(", "):h.note||"Workflow tùy chỉnh: "+(h.custom?"đã cấu hình":"chưa cấu hình"),"small"));
        const a=el("a","Hướng dẫn cài model Wan chính thức");a.href="https://comfyanonymous.github.io/ComfyUI_examples/wan22/";a.target="_blank";a.rel="noopener";p.append(a);
    }catch(e){p.textContent=e.message;}finally{checking=false;}
}
async function list(selected){
    const list=await api("/projects");$("projects").replaceChildren(opt("","Chọn dự án"));
    for(const p of list)$("projects").append(opt(p.id,p.title));
    $("projects").value=selected||"";
}
async function open(id){
    if(dirty&& !confirm("Bỏ các chỉnh sửa chưa lưu?")){$("projects").value=project?.id||"";return;}
    clearTimeout(timer);project=id?await api("/projects/"+id):null;dirty=false;draw();schedule();
}
function refreshSummary(){
    if(!project)return;
    const ready=project.shots.filter(s=>s.clip).length;
    const total=project.shots.reduce((n,s)=>n+(s.clip?(project.media[s.clip]?.duration||0):Number(s.seconds)||0),0);
    $("summary").textContent=project.shots.length+" cảnh · "+ready+" clip sẵn sàng · khoảng "+total.toFixed(1)+" giây";
}
function draw(){
    $("settings").hidden=$("workspace").hidden=!project;
    if(!project)return;
    const locked=busy||isRunning(project);
    $("title").value=project.title;$("format").value=project.format;$("language").value=project.language;
    $("music").replaceChildren(opt("","Không nhạc nền"),...assets("audio").map(([v,l])=>opt(v,l)));$("music").value=project.music;
    $("approved").checked=false;
    const media=$("media");media.replaceChildren();
    for(const [id,a] of Object.entries(project.media)){
        const box=el("div",undefined,"asset");
        if(a.kind==="image"){const i=el("img");i.src=mediaURL(id);i.loading="lazy";i.alt=a.name;box.append(i);}
        if(a.kind==="video"){const v=el("video");v.src=mediaURL(id);v.controls=true;v.preload="none";box.append(v);}
        box.append(el("div",a.name),el("span",a.kind+(a.duration?" · "+a.duration.toFixed(1)+"s":""),"small"));media.append(box);
    }
    const shots=$("shots");shots.replaceChildren();
    project.shots.forEach((s,i)=>{
        const card=el("article",undefined,"shot"),head=el("div",undefined,"line");
        head.append(el("h3",String(i+1).padStart(2,"0")+" · "+s.title));
        const up=button("↑",()=>move(i,-1)),down=button("↓",()=>move(i,1));
        up.disabled=up.disabled||i===0;down.disabled=down.disabled||i===project.shots.length-1;
        head.append(up,down,button("Xóa",()=>{if(confirm("Xóa cảnh khỏi timeline? Clip vẫn còn trong thư viện.")){project.shots.splice(i,1);change();draw();}}));
        card.append(head);const layout=el("div",undefined,"shot-content"),visual=el("div"),form=el("div");
        if(s.clip){const v=el("video");v.src=mediaURL(s.clip);v.controls=true;v.preload="metadata";visual.append(v,el("p","Clip thật · "+(project.media[s.clip]?.duration||0).toFixed(2)+" giây","ok"));}
        else if(s.frame){const img=el("img");img.src=mediaURL(s.frame);img.alt="Ảnh mở đầu";visual.append(img,el("p","Chưa render · ảnh tham chiếu","small"));}
        else visual.append(el("p","Chưa có clip hoặc keyframe.","small"));
        field(visual,"Chọn clip đã render",select(s.clip,[["","Chưa có"],...assets("video")],v=>{s.clip=v;draw();}));
        field(form,"Tên cảnh",input(s.title,v=>s.title=v));
        field(form,"Prompt chuyển động",area(s.prompt,v=>s.prompt=v));
        field(form,"Negative prompt (không bắt buộc)",area(s.negative,v=>s.negative=v));
        const row=el("div",undefined,"grid");field(row,"Engine",select(s.engine,[["wan","Wan 2.2 local"],["framepack","FramePack local (thử nghiệm)"],["custom","Workflow tùy chỉnh"]],v=>{s.engine=v;if(v!=="custom")s.refs=[];draw()}));
        field(row,"Thời lượng (1–8s)",input(s.seconds,v=>s.seconds=v,"number"));field(row,"Bước render (4–50)",input(s.steps,v=>s.steps=v,"number"));
        field(row,"Seed",input(s.seed,v=>s.seed=v,"number"));
        if(s.engine==="framepack")row.append(el("p","FramePack chọn kích thước theo ảnh mở đầu; cần một keyframe.","small"));else field(row,"Kích thước",select(s.size,[["draft","Draft 640×384"],["portrait","Dọc 384×640"],["hd","HD 1280×704"]],v=>s.size=v));form.append(row);
        field(form,"Ảnh mở đầu",select(s.frame,[["","Không (text-to-video)"],...assets("image")],v=>{s.frame=v;draw();}));
        if(s.engine==="custom"){
            const refs=el("select");refs.multiple=true;refs.size=Math.min(5,assets("image").length||1);
            for(const [id,label] of assets("image")){const o=opt(id,label);o.selected=s.refs.includes(id);refs.append(o);}
            refs.onchange=()=>{s.refs=[...refs.selectedOptions].map(o=>o.value);change()};field(form,"Tham chiếu bổ sung theo thứ tự thư viện (tối đa 8)",refs);
        }
        field(form,"Lời thoại / phụ đề",area(s.dialogue,v=>s.dialogue=v));
        field(form,"Âm thanh",select(s.voice,[["clip","Giữ âm thanh clip / không thoại mới"],["local","Thay bằng lời đọc eSpeak"],["file","Thay bằng file thoại nhập"]],v=>{s.voice=v;draw()}));
        if(s.voice==="file")field(form,"File thoại",select(s.audio,[["","Chọn audio"],...assets("audio")],v=>s.audio=v));
        const gen=button(s.clip?"Tạo take mới":"Gen video AI",()=>generate(i),"");form.append(gen);
        layout.append(visual,form);card.append(layout);shots.append(card);
    });
    for(const id of ["title","format","language","music","save","upload","file","kind","assetname","add","batch","approved","export"])$(id).disabled=locked;
    shots.querySelectorAll("input,textarea,select").forEach(e=>e.disabled=locked);
    $("projects").disabled=locked;$("new").disabled=locked;$("newtitle").disabled=locked;
    refreshSummary();showJob();
}
function showJob(){
    const j=project?.job||{};
    if(j.message)say(j.message+(j.total?" · "+(j.done||0)+"/"+j.total:""),j.state==="error"||j.state==="interrupted");
    const box=$("downloads");box.replaceChildren();
    const exports=project?.exports||[];
    for(const e of exports){
        const row=el("p","Phim "+Number(e.duration).toFixed(1)+" giây · ");
        for(const [file,label] of [["film.mp4","Tải MP4"],["film.srt","Tải SRT"]]){const a=el("a",label);a.href=root+path("/export/"+e.id+"/"+file);a.download=file;row.append(a);}
        box.append(row);
    }
    if(j.export_id&&!exports.some(e=>e.id===j.export_id)){
        const a=el("a","Tải phim MP4");a.href=root+path("/export/"+j.export_id+"/film.mp4");a.download="film.mp4";box.append(a);
    }
}
function move(i,d){[project.shots[i],project.shots[i+d]]=[project.shots[i+d],project.shots[i]];change();draw();}
async function save(){
    if(!project)return;
    project=await api(path(),"PUT",project);dirty=false;
}
async function generate(i){
    if(!project.shots[i].prompt.trim())throw Error("Nhập prompt chuyển động.");
    if(!confirm("Render cảnh thật bằng GPU local? Tôi có quyền sử dụng ảnh và khuôn mặt đã chọn."))return;
    await save();const s=project.shots[i];
    project=await api(path("/generate/"+s.id),"POST",{rights:true});
}
async function upload(){
    const f=$("file").files[0];if(!f)throw Error("Chọn một file.");
    if(f.size>64*1024*1024)throw Error("Tối đa 64 MB mỗi file.");
    await save();
    const data=await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(String(r.result).split(",",2)[1]);r.onerror=()=>rej(Error("Không đọc được file"));r.readAsDataURL(f)});
    project=await api(path("/media"),"POST",{kind:$("kind").value,name:$("assetname").value.trim()||f.name,data});
    $("file").value="";$("assetname").value="";
}
async function action(fn){
    if(busy||isRunning(project))return;
    busy=true;
    let error;
    try{await fn();}catch(e){error=e.message;}
    finally{busy=false;draw();schedule();if(error)say(error,true);}
}
function schedule(){
    clearTimeout(timer);if(!isRunning(project))return;
    const id=project.id;
    timer=setTimeout(async()=>{
        try{const next=await api("/projects/"+id);if(project?.id!==id)return;project=next;draw();}
        catch(e){say(e.message+" · Đang thử kết nối lại.",true);}
        schedule();
    },3000);
}
$("check").onclick=check;
$("projects").onchange=()=>action(()=>open($("projects").value));
$("new").onclick=()=>action(async()=>{if(dirty&&!confirm("Bỏ các chỉnh sửa chưa lưu?"))return;project=await api("/projects","POST",{title:$("newtitle").value||"Phim mới"});dirty=false;await list(project.id);$("newtitle").value="";});
for(const id of ["title","format","language","music"])$(id).onchange=()=>{project[id]=$(id).value;change()};
$("save").onclick=()=>action(async()=>{await save();await list(project.id);say("Đã lưu dự án.");});
$("upload").onclick=()=>action(upload);
$("add").onclick=()=>action(()=>{if(project.shots.length>=120)throw Error("Tối đa 120 cảnh.");project.shots.push({title:"Cảnh "+(project.shots.length+1),prompt:"",negative:"",seconds:3,steps:20,seed:Math.floor(Math.random()*4294967296),size:project.format==="portrait"?"portrait":"draft",engine:defaultEngine,voice:"clip",frame:"",refs:[],clip:"",audio:"",dialogue:""});change();});
$("batch").onclick=()=>action(async()=>{const n=project.shots.filter(s=>!s.clip).length;if(!n)throw Error("Tất cả cảnh đã có clip.");if(!confirm("Render lần lượt "+n+" cảnh còn thiếu? Nên thử một cảnh trước. Tôi có quyền sử dụng ảnh đã chọn."))return;await save();project=await api(path("/generate-missing"),"POST",{rights:true});});
$("export").onclick=()=>action(async()=>{if(!$("approved").checked)throw Error("Xác nhận đã duyệt nội dung trước khi xuất.");await save();project=await api(path("/export"),"POST",{approved:true});});
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
(async()=>{try{await list();await check();}catch(e){say(e.message,true);}})();
