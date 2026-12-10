import {existsSync, mkdirSync, copyFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
const subset='node_modules/@ggds/css/subset.mjs';
if (!existsSync(subset)) { console.error('Install official @ggds/css@0.5.0 first'); process.exit(2); }
mkdirSync('static',{recursive:true});
const args=[subset,'--scan','app.py','--scan','core.py','--scan','moderation.py','--out','static/ggds.min.css'];
const result=spawnSync(process.execPath,args,{stdio:'inherit'});
if(result.status!==0)process.exit(result.status||1);
console.log('Loaded minimal official GGDS CSS subset');
