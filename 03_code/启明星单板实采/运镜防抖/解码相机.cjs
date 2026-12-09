// NODE_PATH may point to a local install of gpmf-extract and gopro-telemetry.
"use strict";
const fs = require("node:fs"), path = require("node:path");
const extract = require("gpmf-extract"), telemetry = require("gopro-telemetry");
async function main(){
  const dir=path.join(__dirname,"公开数据","GoPro-GPMF");
  for(const tag of ["hero5","hero6"]){
    const payload=await extract(fs.readFileSync(path.join(dir,tag+".mp4")));
    const result=await telemetry(payload,{stream:["GYRO","ACCL"],timeIn:"MP4",timeOut:"cts"});
    const dev=Object.values(result).find(x=>x.streams?.GYRO && x.streams?.ACCL);
    if(!dev)throw Error("Missing sensor stream: "+tag);
    for(const [key,stream] of Object.entries(dev.streams)){
      if(key!=="GYRO"&&key!=="ACCL")continue;
      if(key==="GYRO" && (!stream.name.includes("(z,x,y)") || stream.units!=="rad/s"))throw Error("Unexpected gyroscope channel convention");
      const head=key==="GYRO"?"time_s,gx_rad_s,gy_rad_s,gz_rad_s":"time_s,up_down_m_s2,right_left_m_s2,forward_back_m_s2";
      const lines=[head];
      let previous=-Infinity;
      for(const q of stream.samples){
        if(!Number.isFinite(q.cts)||q.cts<=previous||q.value.length!==3||!q.value.every(Number.isFinite))throw Error("Invalid sensor timestamp/sample");
        const [a,b,c]=q.value;
        lines.push([q.cts/1000,...(key==="GYRO"?[b,c,a]:[a,b,c])].join(","));
        previous=q.cts;
      }
      fs.writeFileSync(path.join(dir,tag+"-"+key+".csv"),lines.join("\n")+"\n");
      console.log(tag,key,stream.name,stream.units,lines.length-1);
    }
  }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
