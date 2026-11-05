// Offline OCR: all runtime files and language models resolve locally.
const fs = require('node:fs');
const path = require('node:path');
const { createWorker, PSM } = require('./node_modules/tesseract.js');

async function main() {
  const args = process.argv.slice(2);
  const detailMode = args.includes('--detail-title');
  const titleMode = detailMode || args.includes('--title');
  const digitsMode = args.includes('--digits');
  const pagePasses = args.includes('--page-passes');
  const files = args.filter(value => !['--title', '--digits', '--detail-title', '--page-passes'].includes(value));
  const langPath = path.join(__dirname, detailMode ? 'tessdata_detail' : 'tessdata');
  if (detailMode && !fs.existsSync(path.join(langPath, 'vie.traineddata'))) {
    throw new Error('The bundled Vietnamese detail model is unavailable.');
  }
  const worker = await createWorker(digitsMode ? ['eng'] : titleMode ? ['vie'] : ['vie', 'eng'], 1, {
    langPath,
    ...(pagePasses ? { errorHandler: () => {} } : {}),
    cacheMethod: 'none', gzip: false,
    corePath: path.join(__dirname, 'node_modules/tesseract.js-core'),
    workerPath: path.join(__dirname, 'node_modules/tesseract.js/src/worker-script/node/index.js'),
  });
  const pages = [];
  try {
    await worker.setParameters({ tessedit_pageseg_mode: digitsMode ? PSM.SINGLE_LINE : titleMode ? PSM.SINGLE_BLOCK : PSM.AUTO,
      preserve_interword_spaces: '1', tessedit_char_whitelist: digitsMode ? '0123456789' : '' });
    for (const filename of files) {
      try {
        const { data } = await worker.recognize(fs.readFileSync(filename), { rotateAuto: !detailMode }, { text: true, tsv: true });
        const words = [];
        for (const row of data.tsv.split(/\r?\n/).slice(1)) {
          const cells = row.split('\t');
          if (cells.length < 12 || cells[0] !== '5' || !cells.slice(11).join('\t').trim()) continue;
          const [left, top, width, height, confidence] = cells.slice(6, 11).map(Number);
          words.push({text: cells.slice(11).join('\t'), x0:left, x1:left+width, top, bottom:top+height, confidence,
                      line_id: cells.slice(1, 5).join('-')});
        }
        pages.push({text:data.text, words, confidence:data.confidence, rotation:data.rotateRadians || 0});
      } catch (error) {
        if (!pagePasses) throw error;
        pages.push(null);
      }
    }
    process.stdout.write(JSON.stringify(pages));
  } finally {
    await worker.terminate();
  }
}
main().catch(error => { process.stderr.write(String(error.stack || error)); process.exitCode = 1; });
