package io.github.sywan.stockyao;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.core.app.ActivityScenario;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.graphics.Bitmap;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import org.json.*;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.util.concurrent.*;
import java.io.*;
import static org.junit.Assert.*;
@RunWith(AndroidJUnit4.class)
public class StandaloneTest {
    private JSONObject call(PyObject engine,String method,String url,JSONObject body)throws Exception{return new JSONObject(engine.callAttr("request_json",new JSONObject().put("method",method).put("url",url).put("body",body==null?JSONObject.NULL:body).toString()).toString());}
    private JSONObject ok(PyObject engine,String method,String url,JSONObject body)throws Exception{JSONObject r=call(engine,method,url,body);assertEquals(r.toString(),200,r.getInt("status"));return r.getJSONObject("data").getJSONObject("data");}
    private WebView find(View view){if(view instanceof WebView)return (WebView)view;if(view instanceof ViewGroup){ViewGroup group=(ViewGroup)view;for(int i=0;i<group.getChildCount();i++){WebView w=find(group.getChildAt(i));if(w!=null)return w;}}return null;}
    @Test public void standaloneNativeEngineAndActualMarketData() throws Exception {
        Context context=InstrumentationRegistry.getInstrumentation().getTargetContext();PyObject engine=Engine.get(context);
        assertEquals("ON_DEVICE_PYTHON",ok(engine,"GET","/api/android/status",null).getString("backend"));
        Python.getInstance().getModule("app.public_seed").callAttr("enrich",Python.getInstance().getModule("app.storage").callAttr("connect"));
        JSONObject demo=ok(engine,"POST","/api/scans",new JSONObject().put("mode","demo"));
        JSONArray items=ok(engine,"GET","/api/signals?scan_id="+demo.getString("scan_id"),null).getJSONArray("items");
        java.util.Set<String> triggered=new java.util.HashSet<>();
        for(int i=0;i<items.length();i++){JSONObject item=items.getJSONObject(i);if(item.optJSONObject("research")!=null&&item.getJSONObject("research").getString("state").equals("TRIGGERED"))triggered.add(item.getString("symbol"));}
        assertTrue(triggered.contains("A001"));assertTrue(triggered.contains("B002"));assertTrue(triggered.contains("C003"));
        JSONObject start=ok(engine,"POST","/api/android/downloads",new JSONObject().put("days",0));
        JSONObject job=null;long end=System.currentTimeMillis()+240000;
        do {Thread.sleep(1000);JSONObject response=call(engine,"GET","/api/jobs/"+start.getString("job_id"),null);assertEquals(200,response.getInt("status"));job=response.getJSONObject("data").getJSONObject("data");}while(job.getString("status").equals("RUNNING")&&System.currentTimeMillis()<end);
        assertNotEquals("Download timed out: "+job,"RUNNING",job.getString("status"));
        JSONObject health=ok(engine,"GET","/api/data-health?mode=live",null);assertTrue("No actual market data: "+job,health.getInt("with_price")>100);
        assertTrue(ok(engine,"GET","/api/android/status",null).getInt("live_bars")>100);
        JSONObject scan=ok(engine,"POST","/api/scans",new JSONObject().put("mode","live"));assertNotNull(scan.getString("scan_id"));
        JSONObject bars=ok(engine,"GET","/api/securities/TWSE%3A2330/bars?mode=live",null);assertTrue(bars.getJSONArray("items").length()>0);
        assertTrue(bars.getJSONArray("items").getJSONObject(0).getDouble("close")>0);
        File backup=new File(context.getCacheDir(),"native-test-backup.sqlite3");engine.callAttr("export_database",backup.getAbsolutePath());assertTrue(backup.length()>1000);
        int savedBars=ok(engine,"GET","/api/android/status",null).getInt("live_bars");
        String count=String.format(java.util.Locale.US,"%,d",savedBars);
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)){
            boolean loaded=false;long deadline=System.currentTimeMillis()+90000;
            do {Thread.sleep(1500);CountDownLatch latch=new CountDownLatch(1);final boolean[] found={false};scenario.onActivity(activity->{WebView web=find(activity.getWindow().getDecorView());if(web==null){latch.countDown();return;}web.evaluateJavascript("document.body.innerText.includes('手機獨立版') && document.querySelector('.android-panel').innerText.includes('"+count+"')",result->{found[0]="true".equals(result);latch.countDown();});});latch.await(10,TimeUnit.SECONDS);loaded=found[0];}while(!loaded&&System.currentTimeMillis()<deadline);
            assertTrue("Native WebView did not render the live app",loaded);
            scenario.onActivity(activity->find(activity.getWindow().getDecorView()).loadUrl("https://appassets.androidplatform.net/assets/ui/index.html?stock=TWSE%3A2330"));
            loaded=false;deadline=System.currentTimeMillis()+90000;
            do {Thread.sleep(1500);CountDownLatch latch=new CountDownLatch(1);final boolean[] found={false};scenario.onActivity(activity->{WebView web=find(activity.getWindow().getDecorView());web.evaluateJavascript("!!document.querySelector('svg[aria-label^=\"股價、成交量\"]') && document.querySelector('.quote-panel').innerText.includes('2330')",result->{found[0]="true".equals(result);latch.countDown();});});latch.await(10,TimeUnit.SECONDS);loaded=found[0];}while(!loaded&&System.currentTimeMillis()<deadline);
            assertTrue("Real stock candle chart did not render through the native bridge",loaded);
            scenario.onActivity(activity->find(activity.getWindow().getDecorView()).evaluateJavascript("document.querySelector('.chart-panel').scrollIntoView()",null));Thread.sleep(500);
            Bitmap image=InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();assertNotNull("Screenshot unavailable",image);
            android.content.ContentValues values=new android.content.ContentValues();values.put(android.provider.MediaStore.Images.Media.DISPLAY_NAME,"android-live.png");values.put(android.provider.MediaStore.Images.Media.MIME_TYPE,"image/png");values.put(android.provider.MediaStore.Images.Media.RELATIVE_PATH,"Pictures/StockYao-CI");
            android.net.Uri picture=context.getContentResolver().insert(android.provider.MediaStore.Images.Media.EXTERNAL_CONTENT_URI,values);assertNotNull(picture);
            try(OutputStream out=context.getContentResolver().openOutputStream(picture)){assertTrue(image.compress(Bitmap.CompressFormat.PNG,100,out));}
        }
        System.out.println("StockYao Android proof: native Python A/B/C passed; official LIVE bars="+health.getJSONObject("history").getInt("bars")+"; date="+health.optString("latest_available_trade_date")+"; chart and backup passed. No remote backend used.");
    }
}
