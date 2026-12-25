package io.github.sywan.stockyao;
import android.app.*;
import android.os.*;
import android.content.*;
import android.net.Uri;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import androidx.webkit.WebViewAssetLoader;
import com.chaquo.python.PyObject;
import org.json.JSONObject;
import java.io.*;
import java.util.concurrent.*;

public final class MainActivity extends Activity {
    private static final String HOST="appassets.androidplatform.net";
    private final ExecutorService executor=Executors.newSingleThreadExecutor();
    private WebView web; private FrameLayout root; private PyObject engine;
    private byte[] pendingBytes; private File pendingFile;
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        root=new FrameLayout(this); root.setBackgroundColor(0xfff4f7fd);setContentView(root);
        root.setOnApplyWindowInsetsListener((v,insets)->{if(Build.VERSION.SDK_INT>=30){android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars());android.graphics.Insets ime=insets.getInsets(WindowInsets.Type.ime());v.setPadding(bars.left,bars.top,bars.right,Math.max(bars.bottom,ime.bottom));}else v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());return insets;});
        TextView loading=new TextView(this);loading.setText("正在啟動手機內分析引擎…\n第一次使用請先下載行情；不需要其他主機。");loading.setTextSize(18);loading.setPadding(30,60,30,30);root.addView(loading);
        executor.execute(()->{try{engine=Engine.get(this);runOnUiThread(this::openApp);}catch(Exception error){runOnUiThread(()->loading.setText("啟動失敗："+error.getMessage()+"\n請關閉後重新開啟；不必解除安裝。"));}});
    }
    private void openApp(){
        android.content.pm.PackageInfo provider=androidx.webkit.WebViewCompat.getCurrentWebViewPackage(this);
        if(provider!=null){try{if(Integer.parseInt(provider.versionName.split("\\.")[0])<110){root.removeAllViews();TextView message=new TextView(this);message.setText("請先更新 Android System WebView 或 Chrome，再重新開啟妖股雷達。\n此 App 的看盤介面需要較新的網頁引擎。");message.setPadding(30,60,30,30);message.setTextSize(18);root.addView(message);return;}}catch(NumberFormatException ignored){}}
        web=new WebView(this);WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        final WebViewAssetLoader loader=new WebViewAssetLoader.Builder().addPathHandler("/assets/",new WebViewAssetLoader.AssetsPathHandler(this)).build();
        web.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                Uri uri=request.getUrl();if("https".equals(uri.getScheme())&&HOST.equals(uri.getHost())&&uri.getPath()!=null&&uri.getPath().startsWith("/assets/")){WebResourceResponse response=loader.shouldInterceptRequest(uri);if(response!=null)return response;}
                return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",java.util.Collections.emptyMap(),new ByteArrayInputStream("External content is opened in the system browser.".getBytes()));
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){Uri uri=request.getUrl();if("https".equals(uri.getScheme())&&HOST.equals(uri.getHost())&&uri.getPath()!=null&&uri.getPath().startsWith("/assets/"))return false;openExternal(uri.toString());return true;}
        });
        web.setWebChromeClient(new WebChromeClient());
        web.addJavascriptInterface(new Bridge(),"StockYaoAndroid");
        web.setDownloadListener((url,userAgent,disposition,mime,length)->openExternal(url));
        root.removeAllViews();root.addView(web,new FrameLayout.LayoutParams(-1,-1));
        web.loadUrl("https://"+HOST+"/assets/ui/index.html");
    }
    private void openExternal(String value){try{Uri uri=Uri.parse(value);if(!"https".equals(uri.getScheme()))return;startActivity(new Intent(Intent.ACTION_VIEW,uri).addCategory(Intent.CATEGORY_BROWSABLE));}catch(Exception error){Toast.makeText(this,"無法開啟外部連結",Toast.LENGTH_LONG).show();}}
    private void chooseSave(String filename,String mime){Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType(mime);intent.putExtra(Intent.EXTRA_TITLE,filename);startActivityForResult(intent,50);}
    public final class Bridge {
        @JavascriptInterface public void request(String id,String raw){
            if(id==null||!id.matches("[0-9a-fA-F-]{36}:[0-9]{1,12}")||raw==null||raw.length()>2_000_000)return;
            executor.execute(()->{String answer;try{answer=engine.callAttr("request_json",raw).toString();}catch(Exception e){answer="{\"status\":500,\"data\":{\"detail\":"+JSONObject.quote("手機內分析失敗："+e.getMessage())+"}}";}
                final String result=answer;runOnUiThread(()->{if(web==null)return;for(int start=0;start<result.length();){int end=Math.min(result.length(),start+120000);if(end<result.length()&&Character.isHighSurrogate(result.charAt(end-1)))end--;String part=result.substring(start,end);web.evaluateJavascript("window.stockyaoAndroidChunk("+JSONObject.quote(id)+","+JSONObject.quote(part)+","+(end==result.length())+")",null);start=end;}});
            });
        }
        @JavascriptInterface public void openUrl(String url){runOnUiThread(()->openExternal(url));}
        @JavascriptInterface public void saveFile(String filename,String mime,String base64){
            if(base64==null||base64.length()>20_000_000)return;
            runOnUiThread(()->{try{pendingBytes=android.util.Base64.decode(base64,android.util.Base64.DEFAULT);pendingFile=null;chooseSave(filename==null?"StockYao-export":new File(filename).getName(),mime==null?"application/octet-stream":mime);}catch(Exception error){Toast.makeText(MainActivity.this,"匯出失敗",Toast.LENGTH_LONG).show();}});
        }
        @JavascriptInterface public void exportDatabase(){executor.execute(()->{try{File file=new File(getCacheDir(),"StockYao-phone-backup.sqlite3");engine.callAttr("export_database",file.getAbsolutePath());runOnUiThread(()->{pendingFile=file;pendingBytes=null;chooseSave(file.getName(),"application/octet-stream");});}catch(Exception error){runOnUiThread(()->Toast.makeText(MainActivity.this,"備份失敗："+error.getMessage(),Toast.LENGTH_LONG).show());}});}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==50&&result==RESULT_OK&&data!=null&&data.getData()!=null){Uri uri=data.getData();byte[] bytes=pendingBytes;File file=pendingFile;pendingBytes=null;pendingFile=null;executor.execute(()->{try(OutputStream out=getContentResolver().openOutputStream(uri)){if(out==null)throw new IOException("沒有可寫入的位置");if(bytes!=null)out.write(bytes);else if(file!=null)try(InputStream in=new FileInputStream(file)){byte[] buffer=new byte[65536];int n;while((n=in.read(buffer))!=-1)out.write(buffer,0,n);}runOnUiThread(()->Toast.makeText(this,"已儲存到您選擇的位置",Toast.LENGTH_LONG).show());}catch(Exception error){runOnUiThread(()->Toast.makeText(this,"無法儲存："+error.getMessage(),Toast.LENGTH_LONG).show());}});}}
    @Override public void onBackPressed(){if(web!=null&&web.canGoBack()){web.goBack();return;}new AlertDialog.Builder(this).setMessage("要關閉妖股雷達嗎？下載期間請保持 App 在前景；若被系統中斷，下次可重新補齊。").setNegativeButton("繼續使用",null).setPositiveButton("關閉",(d,w)->finish()).show();}
    @Override protected void onDestroy(){if(web!=null){web.removeJavascriptInterface("StockYaoAndroid");web.destroy();web=null;}executor.shutdown();super.onDestroy();}
}
