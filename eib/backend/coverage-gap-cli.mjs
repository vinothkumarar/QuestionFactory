import fs from 'node:fs';
import {prepareBatch} from '../admin/batch-client.mjs';
import {buildCoverageSnapshotQuery} from './coverage-snapshot.mjs';
import {buildCoverageGapReport} from './coverage-gap.mjs';
const [mode,draftFile,snapshotFile]=process.argv.slice(2);
if(!['query','report'].includes(mode)||!draftFile||(mode==='report'&&!snapshotFile)){
 console.error('Usage: node coverage-gap-cli.mjs query DRAFT.json | report DRAFT.json SNAPSHOT.json');process.exit(1);
}
const rows=prepareBatch(JSON.parse(fs.readFileSync(draftFile,'utf8')));
if(mode==='query')process.stdout.write(buildCoverageSnapshotQuery(rows)+'\n');
else process.stdout.write(JSON.stringify(buildCoverageGapReport(rows,JSON.parse(fs.readFileSync(snapshotFile,'utf8'))),null,2)+'\n');
