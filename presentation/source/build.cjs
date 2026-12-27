const path=require('node:path');
require('esbuild').buildSync({entryPoints:[path.join(__dirname,'app.js')],bundle:true,format:'iife',outfile:path.join(__dirname,'../assets/app.js'),minify:true,legalComments:'eof'});
