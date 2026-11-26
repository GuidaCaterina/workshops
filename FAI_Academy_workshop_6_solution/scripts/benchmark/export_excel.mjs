import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';

const require = createRequire(path.join(process.env.BENCHMARK_NODE_MODULES, '..', 'benchmark-resolver.cjs'));
const {Workbook, SpreadsheetFile} = await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const [input, output] = process.argv.slice(2);
const data = JSON.parse(await fs.readFile(input, 'utf8'));
const wb = Workbook.create();
const sheet = wb.worksheets.add('Answer comparison');
sheet.showGridLines = false;
const headers = ['ID', 'Client question', 'Expected behaviour', 'Small — answer', 'Large — answer', 'MiniLM — answer', 'Small evaluation', 'Large evaluation', 'MiniLM evaluation', 'Notes'];
const literal = value => String(value).startsWith('=') ? "'" + value : value;
const readable = value => value.replace(/\[([^\]]+)\]\(\/artifacts\/[^)]+\)/g, '$1');
const rows = data.questions.map(q => [q.id, q.question, q.expected, ...['Small','Large','MiniLM'].map(name => {
  const r = data.results[name]?.[q.id];
  if (!r) return 'NOT RUN: no result available';
  return `${r.status.toUpperCase()}${r.seconds !== undefined ? ` (${r.seconds}s)` : ''}\n\n${readable(r.answer)}`;
}), '', '', '', ''].map(literal));
const end = 7 + rows.length;
sheet.getRange(`A1:J${end}`).format.font = {name:'Arial', size:10, color:'#263445'};
sheet.getRange('A2').values = [['Phase 4 benchmark — answer comparison']];
sheet.getRange('A2').format.font = {size:16, bold:true};
sheet.getRange('A3').values = [[`${data.created} · ${rows.length} questions · candidates ${data.k} · final ${data.n}`]];
sheet.getRange('A4').values = [[`Generator: ${data.generator} · reranker: ${data.reranker}`]];
sheet.getRange('A5').values = [['Generated = answer produced, not a quality judgement. Fill in the yellow evaluations and notes. Sources: document and page in the answer.']];
sheet.getRange('A7:J7').values = [headers];
sheet.getRange(`A8:J${end}`).values = rows;
sheet.tables.add(`A7:J${end}`, true, 'AnswerBenchmark');
sheet.getRange('A7:J7').format = {fill:'#17365D', font:{color:'#FFFFFF',bold:true}, wrapText:true, rowHeight:32};
sheet.getRange(`A8:J${end}`).format.wrapText = true;
sheet.getRange(`A8:J${end}`).format.verticalAlignment = 'top';
for (const [col,width] of [['A',6],['B',42],['C',42],['D',85],['E',85],['F',85],['G',20],['H',20],['I',20],['J',40]]) {
  sheet.getRange(`${col}7:${col}${end}`).format.columnWidth = width;
}
for (let i=0; i<rows.length; i++) {
  const lines = Math.max(...rows[i].slice(1,6).map((text,j) => String(text).split('\n').reduce((sum,line)=>sum+Math.max(1,Math.ceil(line.length/(j<2?40:82))),0)));
  sheet.getRange(`A${i+8}:J${i+8}`).format.rowHeight = Math.min(409, Math.max(90, lines*14+12));
}
sheet.getRange(`G8:J${end}`).format.fill = '#FFF2CC';
sheet.getRange(`G8:I${end}`).dataValidation = {rule:{type:'list',values:['Adequate','Partial','Inadequate','Not assessable']}};
sheet.freezePanes.freezeRows(7);
sheet.freezePanes.freezeColumns(1);
wb.recalculate();
const check = await wb.inspect({kind:'table',range:'Answer comparison!A7:C9',include:'values',tableMaxRows:3,tableMaxCols:3,maxChars:600});
if (!check.ndjson) throw new Error('Worksheet verification failed');
await (await SpreadsheetFile.exportXlsx(wb)).save(output);
console.log('Excel created: one sheet, side-by-side answers, manual evaluations.');
