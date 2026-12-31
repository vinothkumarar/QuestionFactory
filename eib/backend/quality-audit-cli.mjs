import fs from 'node:fs';
import {prepareBatch} from '../admin/batch-client.mjs';
import {buildQualityAudit} from './quality-audit.mjs';
const [draft,snapshot]=process.argv.slice(2);
if(!draft||!snapshot)throw Error('Usage: node quality-audit-cli.mjs PRIVATE-DRAFT.json SNAPSHOT.json');
const rows=prepareBatch(JSON.parse(fs.readFileSync(draft,'utf8')));
process.stdout.write(JSON.stringify(buildQualityAudit(rows,JSON.parse(fs.readFileSync(snapshot,'utf8'))),null,2)+'\n');
