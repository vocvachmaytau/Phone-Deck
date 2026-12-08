/* Cảnh nền dưới bầu trời của ô thời tiết: Thành phố / Ngoại thành / Đồi núi.
   Dùng chung cho trang điện thoại (trang.html) và trang máy tính (ket_noi.html); chương trình chèn thẳng tệp này vào hai trang.
   Cần sẵn các hàm mixc, rgb, sseed của phần vẽ bầu trời. Viết kiểu cũ (ES5) để chạy được trên iPad iOS 12. */
var CN_SCENES=[["city","Thành phố","nhà cao tầng, đèn sáng theo giờ"],["suburb","Ngoại thành","một ngôi nhà, hàng cây và dải đèn đường"],["hills","Đồi núi","đồi thấp như trước"]];
function cnClamp(x,a,b){return Math.max(a,Math.min(b,x));}
/* tỉ lệ nhà bật đèn theo giờ trong ngày (chưa tính trời sáng hay tối) */
function cnShare(hr,scene){var city=scene==="city",v;
 if(hr>=17&&hr<22)v=city?0.78:0.62;
 else if(hr>=22)v=(city?0.78:0.62)-(hr-22)/2*(city?0.66:0.56);
 else if(hr<5)v=city?0.1:0.05;
 else if(hr<7)v=(city?0.1:0.05)+(hr-5)/2*0.18;
 else v=city?0.35:0.2;
 return v;}
/* trời tối tới đâu: 0 = trời sáng (đèn không thấy), 1 = tối hẳn */
function cnDark(st){return cnClamp((0.14-st.alt)/0.32,0,1)*(1-st.c*0.15)+st.c*0.12*(st.alt<0.3?1:0);}
function cnBuild(S,w,h,scene){var L=[],i,x;S.scene=scene;S.cacheKey="";
 if(scene==="city"){
  x=-w*0.02;i=0;while(x<w*1.02){var bw=w*(0.035+sseed(i+11)*0.045),bh=h*(0.2+sseed(i+21)*0.22)*(sseed(i+31)<0.12?1.3:1);L.push({l:0,x:x,w:bw,h:bh,ant:sseed(i+41)<0.25,s:i});x+=bw+w*(0.003+sseed(i+51)*0.01);i++;}
  x=-w*0.03;i=200;while(x<w*1.03){var bw2=w*(0.045+sseed(i+11)*0.06),bh2=h*(0.09+sseed(i+21)*0.14);L.push({l:1,x:x,w:bw2,h:bh2,ant:false,s:i,step:sseed(i+61)<0.35});x+=bw2+w*(0.002+sseed(i+51)*0.006);i++;}
  S.ground=h*0.97;}
 else if(scene==="suburb"){
  x=w*0.01;i=400;while(x<w){var hw=w*(0.04+sseed(i+11)*0.03),hh=h*(0.06+sseed(i+21)*0.05),two=sseed(i+71)<0.3;
   if(sseed(i+81)<0.45)L.push({k:"tree",x:x+hw*0.5,r:h*(0.035+sseed(i+91)*0.03),s:i});
   else L.push({k:"house",x:x,w:hw,h:hh*(two?1.6:1),two:two,s:i});
   x+=hw+w*(0.03+sseed(i+51)*0.07);i++;}
  /* chỉ giữ ngôi nhà thứ 2 từ trái sang; các nhà còn lại thay bằng một dải đèn đường đều nhau */
  var houses=L.filter(function(o){return o.k==="house";}),keep=houses[1]||houses[0];
  L=L.filter(function(o){return o.k==="tree"&&(!keep||o.x<keep.x-w*0.03||o.x>keep.x+keep.w+w*0.03);});if(keep)L.push(keep);
  var step=w*0.075;for(x=step*0.5;x<w;x+=step){if(keep&&x>keep.x-w*0.025&&x<keep.x+keep.w+w*0.025)continue;L.push({k:"lamp",x:x,s:Math.round(x)});}
  S.ground=h*0.9;}
 else S.ground=h*0.82;
 S.lay=L;}
/* phần đứng yên (nhà, cửa sổ, đèn đường): vẽ vào ảnh đệm, chỉ vẽ lại khi trời / đèn đổi, đỡ nặng cho máy cũ */
function cnStatic(c,w,h,st,col,S){var dk=cnDark(st),share=cnShare(st.hr,S.scene),i,b,warm=[255,206,120],cool=[214,232,255];
 if(S.scene==="city"){
  var far=mixc(col.bot,mixc(col.top,[20,22,34],0.5),0.55),near=mixc(col.bot,[8,9,14],0.78);
  if(dk>0.2){var gl=c.createLinearGradient(0,h*0.45,0,h);gl.addColorStop(0,"rgba(255,170,90,0)");gl.addColorStop(1,"rgba(255,170,90,"+(0.22*dk*share/0.78)+")");c.fillStyle=gl;c.fillRect(0,h*0.45,w,h*0.55);}
  for(var pass=0;pass<2;pass++){
   for(i=0;i<S.lay.length;i++){b=S.lay[i];if(b.l!==pass)continue;var top=S.ground-b.h;
    c.fillStyle=rgb(pass?near:far);c.fillRect(b.x,top,b.w,b.h+h);
    if(b.step)c.fillRect(b.x+b.w*0.2,top-h*0.04,b.w*0.6,h*0.05);
    if(b.ant)c.fillRect(b.x+b.w*0.48,top-h*0.07,Math.max(1,w*0.0016),h*0.07);
    if(dk<0.04)continue;var ww=Math.max(1.5,w*(pass?0.0042:0.0032)),wh=ww*1.25,gx=ww*0.9,gy=wh*0.8,cols=Math.floor((b.w-gx)/(ww+gx)),rows=Math.floor((b.h-gy*2)/(wh+gy)),r,k;
    var ox=b.x+(b.w-(cols*(ww+gx)-gx))/2;
    for(r=0;r<rows;r++)for(k=0;k<cols;k++){var sd=sseed(b.s*131+r*17+k*7),blk=sseed(b.s*71+r*3+Math.floor(k/3));
     if(sd*0.6+blk*0.4>=share)continue;
     c.fillStyle=rgb(sseed(b.s*3+r*5+k)<0.25?cool:warm,(pass?0.92:0.6)*dk);c.fillRect(ox+k*(ww+gx),top+gy+r*(wh+gy),ww,wh);}}}
  if(dk>0.2){c.fillStyle="rgba(255,190,110,"+(0.35*dk)+")";c.fillRect(0,S.ground-1,w,2);}
  return;}
 var hillFar=mixc(col.bot,mixc(col.top,[16,18,28],0.6),0.45);c.fillStyle=rgb(hillFar);c.beginPath();c.moveTo(0,h);
 for(i=0;i<=30;i++)c.lineTo(i/30*w,h*0.8-(Math.sin(i*0.55+1)*0.5+Math.sin(i*1.7)*0.2+0.6)*h*0.07);c.lineTo(w,h);c.closePath();c.fill();
 var gnd=mixc(col.bot,[12,14,12],0.75),obj=mixc(col.bot,[6,7,9],0.82);c.fillStyle=rgb(gnd);c.fillRect(0,S.ground,w,h-S.ground);
 c.fillStyle=rgb(mixc(gnd,[0,0,0],0.35));c.fillRect(0,S.ground+h*0.025,w,h*0.035);
 if(dk>0.25){c.fillStyle="rgba(255,220,160,"+(0.25*dk)+")";for(var dx=0;dx<w;dx+=w*0.03)c.fillRect(dx,S.ground+h*0.041,w*0.012,Math.max(1,h*0.004));}
 for(i=0;i<S.lay.length;i++){b=S.lay[i];
  if(b.k==="tree"){c.fillStyle=rgb(obj);c.fillRect(b.x-1,S.ground-b.r*1.4,2,b.r*1.4);c.beginPath();c.arc(b.x,S.ground-b.r*1.6,b.r,0,6.29);c.fill();continue;}
  if(b.k==="lamp"){var lh=h*0.13,pw=Math.max(1,w*0.0016),arm=w*0.012,hx=b.x+arm,hy=S.ground-lh;c.fillStyle=rgb(obj);c.fillRect(b.x,hy,pw,lh);c.fillRect(b.x,hy,arm+pw,pw);
   if(dk>0.25){var lg=c.createRadialGradient(hx,hy,0,hx,hy,h*0.1);lg.addColorStop(0,"rgba(255,214,150,"+(0.6*dk)+")");lg.addColorStop(1,"rgba(255,214,150,0)");c.fillStyle=lg;c.fillRect(hx-h*0.11,hy-h*0.11,h*0.22,h*0.22);
    var pool=c.createRadialGradient(hx,S.ground+h*0.02,0,hx,S.ground+h*0.02,w*0.035);pool.addColorStop(0,"rgba(255,210,140,"+(0.35*dk)+")");pool.addColorStop(1,"rgba(255,210,140,0)");c.fillStyle=pool;c.fillRect(hx-w*0.04,S.ground-h*0.02,w*0.08,h*0.08);
    c.fillStyle="rgba(255,236,200,"+dk+")";c.beginPath();c.arc(hx,hy+pw,Math.max(1.5,w*0.0022),0,6.29);c.fill();}continue;}
  var top2=S.ground-b.h;c.fillStyle=rgb(obj);c.fillRect(b.x,top2,b.w,b.h);
  c.beginPath();c.moveTo(b.x-b.w*0.08,top2);c.lineTo(b.x+b.w/2,top2-b.h*(b.two?0.35:0.6));c.lineTo(b.x+b.w*1.08,top2);c.closePath();c.fill();
  if(dk>0.04){var nwin=b.two?4:2,wsz=b.w*0.18;for(var q=0;q<nwin;q++){if(sseed(b.s*11+q)>=share)continue;var wx=b.x+b.w*(q%2?0.62:0.2),wy=top2+(b.two&&q>1?b.h*0.55:b.h*0.2);
   c.fillStyle=rgb(warm,0.9*dk);c.fillRect(wx,wy,wsz,wsz*1.1);}}}}
/* vẽ cảnh lên khung bầu trời. ratio = số điểm ảnh thật trên 1 đơn vị vẽ */
function cnDraw(c,w,h,st,col,ts,S,scene,ratio){
 if(S.scene!==scene||S.cw!==w||S.ch!==h){S.cw=w;S.ch=h;cnBuild(S,w,h,scene);}
 if(scene!=="city"&&scene!=="suburb"){var i,horizon=h*0.82;c.fillStyle=rgb(mixc(col.bot,[10,10,16],0.7));c.beginPath();c.moveTo(0,h);
  for(i=0;i<=24;i++){c.lineTo(i/24*w,horizon-(Math.sin(i*0.9)*0.5+Math.sin(i*2.3)*0.25+0.6)*h*0.06);}c.lineTo(w,h);c.closePath();c.fill();return;}
 var dk=cnDark(st),key=[Math.round(dk*30),Math.round(cnShare(st.hr,scene)*30),Math.round(col.bot[0]/6),Math.round(col.bot[1]/6),Math.round(col.bot[2]/6),Math.round(col.top[2]/6)].join(",");
 if(!S.off||S.cacheKey!==key){S.cacheKey=key;ratio=ratio||1;if(!S.off)S.off=document.createElement("canvas");S.off.width=Math.round(w*ratio);S.off.height=Math.round(h*ratio);
  var o=S.off.getContext("2d");o.setTransform(ratio,0,0,ratio,0,0);o.clearRect(0,0,w,h);cnStatic(o,w,h,st,col,S);}
 c.drawImage(S.off,0,0,w,h);
 if(scene==="city"&&dk>0.3){for(var j=0;j<S.lay.length;j++){var b=S.lay[j];if(!b.ant||Math.sin(ts/600+b.s)<=0.2)continue;
  c.fillStyle="rgba(255,60,50,"+(0.9*dk)+")";c.beginPath();c.arc(b.x+b.w*0.48+0.5,S.ground-b.h-h*0.07,Math.max(1.5,w*0.0022),0,6.29);c.fill();}}}
