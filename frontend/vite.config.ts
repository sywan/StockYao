import { defineConfig } from 'vite'
export default defineConfig(({mode})=>({base:mode==='public'?'/StockYao/':'/',build:{target:'esnext',outDir:mode==='public'?'dist-public':'dist'},server:{host:'127.0.0.1',port:5173,strictPort:true,proxy:{'/api':process.env.API_TARGET||'http://127.0.0.1:8000','/health':process.env.API_TARGET||'http://127.0.0.1:8000'}}}))
