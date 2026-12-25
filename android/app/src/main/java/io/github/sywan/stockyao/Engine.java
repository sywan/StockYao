package io.github.sywan.stockyao;
import android.content.Context;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
public final class Engine {
    private static PyObject engine;
    public static synchronized PyObject get(Context context) throws IOException {
        if (engine != null) return engine;
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context.getApplicationContext()));
        File folder = new File(context.getFilesDir(), "stockyao"); folder.mkdirs();
        File config = new File(folder, "strategies.yaml");
        try(InputStream in=context.getAssets().open("engine-config/strategies.yaml"); OutputStream out=new FileOutputStream(config)){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}
        PyObject candidate=Python.getInstance().getModule("app.android_api");
        candidate.callAttr("configure",folder.getAbsolutePath(),config.getAbsolutePath(),BuildConfig.VERSION_CODE,BuildConfig.SOURCE_COMMIT);
        engine=candidate;return engine;
    }
}
