"use strict";
const DigitReader=(()=>{
  // Each semicolon delimits a stroke. Coordinates are upright, Y positive up.
  const atlas={
    0:["50,100 74,96 89,76 93,48 85,19 64,2 37,0 16,17 7,46 11,73 28,96 50,100"],
    1:["25,73 48,99 48,0","50,100 50,0","22,72 48,100 48,2;22,1 77,1"],
    2:["2,59 14,81 32,98 57,100 79,94 90,78 87,62 74,46 50,31 26,17 4,1 31,2 87,2","6,74 27,96 63,99 83,82 79,63 50,39 9,1 88,0"],
    3:["2,83 22,96 51,100 76,93 85,79 79,64 60,52 34,48 58,49 81,39 87,23 77,9 55,1 28,3 4,17","10,95 85,95 44,55 72,51 89,32 79,12 50,2 15,14"],
    4:["69,100 7,36 88,36;68,100 68,1","22,100 8,36 88,37;65,84 65,0"],
    5:["87,99 24,99 15,55 42,62 68,58 85,40 83,21 64,4 40,0 12,12"],
    6:["78,99 50,96 30,77 13,53 10,30 18,10 38,1 59,3 77,17 81,35 72,50 53,56 30,52 11,34"],
    7:["5,100 91,100 38,0","4,100 88,100 37,0;30,50 73,50"],
    8:["50,50 26,65 15,80 25,95 49,100 71,94 81,79 69,63 50,50 25,37 14,20 24,6 48,0 72,6 85,24 73,41 50,50",
       "49,50 78,68 82,82 70,96 49,100 27,96 16,82 20,67 49,50 77,34 82,20 69,5 49,0 28,5 16,20 21,34 49,50"],
    9:["81,71 73,89 56,99 33,98 14,83 12,61 23,48 45,42 68,52 81,74 81,51 73,27 55,9 33,0"]
  };
  function sample(strokes){
    const edges=[],points=strokes.flat();let total=0;
    if(!points.length)return null;
    let lo=[Infinity,Infinity],hi=[-Infinity,-Infinity];
    for(const p of points)for(let k=0;k<2;k++){lo[k]=Math.min(lo[k],p[k]);hi[k]=Math.max(hi[k],p[k]);}
    const size=Math.max(hi[0]-lo[0],hi[1]-lo[1]);
    for(const stroke of strokes)for(let j=1;j<stroke.length;j++){
      const a=stroke[j-1],b=stroke[j],len=Math.hypot(a[0]-b[0],a[1]-b[1]);
      if(len){edges.push({a,b,len,start:total});total+=len;}
    }
    if(!edges.length||!size)return null;
    const cloud=[];let k=0;
    for(let j=0;j<56;j++){
      const d=total*j/55;
      while(k<edges.length-1 && edges[k+1].start<=d)k++;
      const e=edges[k], u=(d-e.start)/e.len;
      cloud.push([0,1].map(i=>(e.a[i]+u*(e.b[i]-e.a[i])-(hi[i]+lo[i])/2)/size));
    }
    return {cloud,size,length:total/size};
  }
  const templates=Object.entries(atlas).flatMap(([digit,strings])=>strings.map(str=>({
    digit, ...sample(str.split(";").map(st=>st.split(" ").map(p=>p.split(",").map(Number))))
  })));
  function distance(a,b){
    function directed(from,to){
      let sum=0;
      for(const [x,y] of from){
        let best=Infinity;
        for(const p of to){const dx=x-p[0],dy=y-p[1];best=Math.min(best,dx*dx+dy*dy);}
        sum+=best;
      }
      return Math.sqrt(sum/from.length);
    }
    return .5*(directed(a.cloud,b.cloud)+directed(b.cloud,a.cloud))+.035*Math.abs(Math.log(a.length/b.length));
  }
  function classify(strokes){
    const shape=sample(strokes);
    if(!shape||shape.size<1||shape.length>10||strokes.flat().length<8)return null;
    const scores=Array(10).fill(Infinity);
    for(const t of templates)scores[t.digit]=Math.min(scores[t.digit],distance(shape,t));
    const order=Array.from(scores.keys()).sort((a,b)=>scores[a]-scores[b]);
    if(scores[order[0]]>.13||scores[order[1]]-scores[order[0]]<.009)return null;
    return String(order[0]);
  }
  return {classify};
})();
if(typeof module!=="undefined")module.exports=DigitReader;
