package ru.emcotransport.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Native Android shell. Business records and authentication stay on the EMCO server. */
public class MainActivity extends Activity {
    private static final int RED=Color.rgb(197,39,35), DARK=Color.rgb(32,33,36);
    private static final int BG=Color.rgb(241,242,244), INK=Color.rgb(34,37,41);
    private static final int PICK_FILE=112, PICK_CAMERA=113, SAVE_DOCUMENT=114;
    private static final long MAX_DOCUMENT=100L*1024*1024;
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private LinearLayout root;
    private WebView web;
    private TextView connection;
    private ProgressBar progress;
    private String origin="";
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> chooseCallback;
    private Uri cameraUri;
    private File cameraFile, pendingFile;
    private boolean downloading=false, mainFailed=false;
    private Dialog popup;
    private WebView popupWeb;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs=getSharedPreferences("emco",MODE_PRIVATE);
        WebView.setWebContentsDebuggingEnabled(false);
        getWindow().setStatusBarColor(DARK);
        getWindow().setNavigationBarColor(DARK);
        root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(DARK);
        root.setOnApplyWindowInsetsListener((v, insets)->{
            if(Build.VERSION.SDK_INT>=30){
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                v.setPadding(bars.left,bars.top,bars.right,bars.bottom);
            } else v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            return insets;
        });
        setContentView(root);
        root.requestApplyInsets();
        cleanupOldCache();
        String saved=prefs.getString("origin","");
        if(!saved.isEmpty()){
            try { origin=OriginPolicy.normalize(saved); showWorkspace(); return; }
            catch(IllegalArgumentException ignored){prefs.edit().remove("origin").apply();}
        }
        showConnect();
    }

    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private GradientDrawable rounded(int c, int radius){
        GradientDrawable d=new GradientDrawable();d.setColor(c);d.setCornerRadius(dp(radius));return d;
    }
    private TextView text(String value,int sp,int color,boolean bold){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(sp);t.setTextColor(color);
        if(bold)t.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return t;
    }
    private Button btn(String label, boolean primary){
        Button b=new Button(this);b.setText(label);b.setTextSize(13);b.setAllCaps(false);
        b.setTextColor(primary?Color.WHITE:DARK);b.setBackground(rounded(primary?RED:Color.WHITE,10));
        b.setPadding(dp(14),dp(10),dp(14),dp(10));b.setMinHeight(dp(44));b.setMinimumHeight(dp(44));
        return b;
    }
    private LinearLayout vertical(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    private void toast(String msg){Toast.makeText(this,msg,Toast.LENGTH_LONG).show();}
    private void removeWorkspace(){
        if(popup!=null)popup.dismiss();
        if(web!=null){web.stopLoading();web.destroy();web=null;}
        connection=null;progress=null;root.removeAllViews();
    }

    private void showConnect(){
        removeWorkspace();
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackgroundColor(BG);
        LinearLayout content=vertical();
        content.setPadding(dp(18),dp(18),dp(18),dp(26));
        scroll.addView(content,new ScrollView.LayoutParams(-1,-2));
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        FrameLayout hero=new FrameLayout(this);
        hero.setBackground(rounded(DARK,17));hero.setClipToOutline(true);
        ImageView photo=new ImageView(this);photo.setImageResource(ru.emcotransport.mobile.R.drawable.industrial);
        photo.setScaleType(ImageView.ScaleType.CENTER_CROP);hero.addView(photo,new FrameLayout.LayoutParams(-1,-1));
        View shade=new View(this);shade.setBackgroundColor(0xB8202124);hero.addView(shade,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout heroText=vertical();heroText.setPadding(dp(20),dp(20),dp(20),dp(20));
        heroText.setGravity(Gravity.BOTTOM);
        ImageView icon=new ImageView(this);icon.setImageResource(ru.emcotransport.mobile.R.drawable.emco_icon);
        heroText.addView(icon,new LinearLayout.LayoutParams(dp(54),dp(54)));
        TextView title=text("EMCO TRANSPORT",26,Color.WHITE,true);title.setPadding(0,dp(9),0,0);heroText.addView(title);
        TextView sub=text("Работа с заявками и ТТН",14,0xFFE2E5E8,false);heroText.addView(sub);
        hero.addView(heroText,new FrameLayout.LayoutParams(-1,-1));
        content.addView(hero,new LinearLayout.LayoutParams(-1,dp(200)));

        LinearLayout card=vertical();card.setPadding(dp(18),dp(18),dp(18),dp(18));card.setBackground(rounded(Color.WHITE,15));
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-1,-2);cp.topMargin=dp(16);content.addView(card,cp);
        card.addView(text("Подключение к серверу",21,INK,true));
        TextView info=text("Запустите start.bat на рабочем компьютере. Подключите телефон к той же разрешённой сети и введите адрес сервера из консоли.",14,0xFF60666E,false);
        info.setPadding(0,dp(8),0,dp(16));card.addView(info);
        card.addView(text("Адрес EMCO Transport",12,INK,true));
        EditText address=new EditText(this);address.setSingleLine(true);address.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        address.setTextSize(16);address.setTextColor(INK);address.setHintTextColor(0xFF747C85);address.setHint("http://192.168.1.10:8080");
        address.setText(origin);address.setPadding(dp(12),dp(10),dp(12),dp(10));
        GradientDrawable field=rounded(BG,8);field.setStroke(dp(1),0xFFDCE0E3);address.setBackground(field);
        LinearLayout.LayoutParams ap=new LinearLayout.LayoutParams(-1,dp(52));ap.topMargin=dp(6);card.addView(address,ap);
        Button connect=btn("Подключиться",true);LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(-1,dp(48));bp.topMargin=dp(14);card.addView(connect,bp);
        TextView note=text("HTTPS рекомендуется. HTTP доступен только для локального IP после подтверждения.",12,0xFF687078,false);
        note.setPadding(0,dp(12),0,0);card.addView(note);
        connect.setOnClickListener(v->{
            try{
                String next=OriginPolicy.normalize(address.getText().toString());
                if(next.startsWith("http://")){
                    new AlertDialog.Builder(this).setTitle("Незашифрованное подключение")
                        .setMessage("HTTP не шифрует логин, пароль и документы. Используйте только доверенную рабочую сеть, если это разрешено IT. Для мобильного доступа вне такой сети нужен HTTPS.")
                        .setNegativeButton("Отмена",null).setPositiveButton("Подключиться",(d,w)->connect(next)).show();
                } else connect(next);
            }catch(IllegalArgumentException e){address.setError(e.getMessage());address.requestFocus();}
        });
    }

    private void connect(String next){
        if(!next.equals(origin)){
            // Do not carry cookies from a previously selected server into a new workspace.
            CookieManager.getInstance().removeAllCookies(done->{
                if(!isFinishing()&&!isDestroyed()){CookieManager.getInstance().flush();saveAndOpen(next);}
            });
        } else saveAndOpen(next);
    }
    private void saveAndOpen(String next){origin=next;prefs.edit().putString("origin",next).apply();showWorkspace();}
    private void showWorkspace(){
        removeWorkspace();
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);top.setPadding(dp(10),dp(6),dp(10),dp(6));top.setBackgroundColor(DARK);
        ImageView icon=new ImageView(this);icon.setImageResource(ru.emcotransport.mobile.R.drawable.emco_icon);top.addView(icon,new LinearLayout.LayoutParams(dp(34),dp(34)));
        LinearLayout labels=vertical();labels.setPadding(dp(8),0,dp(5),0);
        labels.addView(text("EMCO Transport",15,Color.WHITE,true));connection=text("Подключение…",11,0xFFC9CED2,false);connection.setSingleLine(true);labels.addView(connection);
        top.addView(labels,new LinearLayout.LayoutParams(0,-2,1));
        Button refresh=btn("↻",false);refresh.setContentDescription("Обновить");top.addView(refresh,new LinearLayout.LayoutParams(dp(44),dp(40)));
        Button server=btn("Сервер",false);LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(-2,dp(40));sp.leftMargin=dp(5);top.addView(server,sp);
        root.addView(top,new LinearLayout.LayoutParams(-1,-2));
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);progress.setMax(100);
        root.addView(progress,new LinearLayout.LayoutParams(-1,dp(3)));
        web=makeWebView(false);root.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        server.setOnClickListener(v->showConnect());
        refresh.setOnClickListener(v->{if(web!=null)web.reload();});
        if(origin.startsWith("http://"))connection.setText("HTTP · локальная сеть");
        mainFailed=false;web.loadUrl(origin+"/");
    }

    private WebView makeWebView(boolean isPopup){
        WebView view=new WebView(this);
        WebSettings settings=view.getSettings();
        settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);settings.setAllowContentAccess(true);
        settings.setAllowFileAccessFromFileURLs(false);settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setSupportMultipleWindows(!isPopup);settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setUserAgentString(settings.getUserAgentString()+" EMCOTransportAndroid/1.0");
        if(Build.VERSION.SDK_INT>=26)settings.setSafeBrowsingEnabled(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(view,false);
        view.setWebViewClient(new WebViewClient(){
            private boolean navigate(String url){
                if(isPopup&&url.equals("about:blank"))return false;
                if(!OriginPolicy.sameOrigin(origin,url)){toast("Переход за пределы рабочего сервера заблокирован.");return true;}
                if(OriginPolicy.documentDownload(origin,url)){download(url,null,null);if(isPopup&&popup!=null)popup.dismiss();return true;}
                return false;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest r){return navigate(r.getUrl().toString());}
            @Override public boolean shouldOverrideUrlLoading(WebView w,String url){return navigate(url);}
            @Override public WebResourceResponse shouldInterceptRequest(WebView w,WebResourceRequest r){
                String scheme=r.getUrl().getScheme();
                if(("http".equalsIgnoreCase(scheme)||"https".equalsIgnoreCase(scheme))&&!OriginPolicy.sameOrigin(origin,r.getUrl().toString()))
                    return new WebResourceResponse("text/plain","utf-8",403,"Blocked",java.util.Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));
                return null;
            }
            @Override public void onPageStarted(WebView w,String url,android.graphics.Bitmap icon){if(!isPopup)mainFailed=false;}
            @Override public void onReceivedSslError(WebView w,SslErrorHandler h,SslError e){
                if(!isPopup)mainFailed=true;h.cancel();if(connection!=null)connection.setText("Сертификат не доверен");toast("HTTPS-сертификат не прошёл проверку. Обратитесь к IT.");
            }
            @Override public void onReceivedError(WebView w, WebResourceRequest r, WebResourceError e){
                if(r.isForMainFrame()&&connection!=null){if(!isPopup)mainFailed=true;connection.setText("Нет связи • проверьте сеть и сервер");toast("Не удалось открыть сервер. Проверьте адрес и соединение.");}
            }
            @Override public void onPageFinished(WebView w,String url){
                if(!isPopup&&!mainFailed&&connection!=null&&OriginPolicy.sameOrigin(origin,url)){
                    connection.setText(origin.startsWith("https://")?"HTTPS · рабочий сервер":"HTTP · локальная сеть");
                    CookieManager.getInstance().flush();
                }
            }
        });
        view.setDownloadListener((url,ua,disposition,mime,length)->{
            download(url,mime,disposition);if(isPopup&&popup!=null)popup.dismiss();
        });
        view.setWebChromeClient(new WebChromeClient(){
            @Override public void onProgressChanged(WebView w,int value){
                if(!isPopup&&progress!=null){progress.setProgress(value);progress.setVisibility(value>=100?View.INVISIBLE:View.VISIBLE);}
            }
            @Override public boolean onCreateWindow(WebView w,boolean dialog,boolean gesture,android.os.Message message){
                if(isPopup||!gesture||!OriginPolicy.sameOrigin(origin,w.getUrl()))return false;
                showPopup((WebView.WebViewTransport)message.obj,message);
                return true;
            }
            @Override public void onCloseWindow(WebView w){if(isPopup&&popup!=null)popup.dismiss();}
            @Override public boolean onShowFileChooser(WebView w,ValueCallback<Uri[]> cb,FileChooserParams params){
                if(isPopup||!OriginPolicy.sameOrigin(origin,w.getUrl())){cb.onReceiveValue(null);return true;}
                if(chooseCallback!=null)chooseCallback.onReceiveValue(null);
                chooseCallback=cb;
                try{
                    if(params.isCaptureEnabled()){
                        File dir=new File(getCacheDir(),"camera");if(!dir.exists()&&!dir.mkdirs())throw new IllegalStateException();
                        cameraFile=File.createTempFile("photo-",".jpg",dir);
                        cameraUri=FileProvider.getUriForFile(MainActivity.this,getPackageName()+".camera",cameraFile);
                        Intent camera=new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                        camera.putExtra(MediaStore.EXTRA_OUTPUT,cameraUri);
                        camera.setClipData(ClipData.newRawUri("EMCO photo",cameraUri));
                        camera.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                        try{startActivityForResult(camera,PICK_CAMERA);return true;}
                        catch(Exception ex){if(cameraFile!=null)cameraFile.delete();cameraFile=null;cameraUri=null;}
                    }
                    Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);pick.setType("*/*");
                    boolean imagesOnly=false;
                    String[] accepts=params.getAcceptTypes();
                    if(accepts!=null&&accepts.length>0){
                        boolean pdf=false,image=false;
                        for(String type:accepts){String v=type.toLowerCase(Locale.ROOT);pdf|=v.contains("pdf");image|=v.contains("image")||v.matches(".*(jpg|jpeg|png|webp).*");}
                        imagesOnly=image&&!pdf;
                    }
                    pick.putExtra(Intent.EXTRA_MIME_TYPES,imagesOnly?new String[]{"image/jpeg","image/png","image/webp"}:
                            new String[]{"application/pdf","image/jpeg","image/png","image/webp"});
                    pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,params.getMode()==FileChooserParams.MODE_OPEN_MULTIPLE);
                    startActivityForResult(pick,PICK_FILE);
                }catch(Exception e){chooseCallback.onReceiveValue(null);chooseCallback=null;toast("Не удалось открыть выбор файла.");}
                return true;
            }
        });
        return view;
    }

    private void showPopup(WebView.WebViewTransport transport,android.os.Message message){
        if(popup!=null)popup.dismiss();
        Dialog d=new Dialog(this,android.R.style.Theme_Material_Light_NoActionBar);popup=d;
        LinearLayout panel=vertical();panel.setBackgroundColor(Color.WHITE);
        LinearLayout bar=new LinearLayout(this);bar.setGravity(Gravity.CENTER_VERTICAL);bar.setBackgroundColor(DARK);bar.setPadding(dp(10),dp(7),dp(10),dp(7));
        TextView title=text("Документ",17,Color.WHITE,true);bar.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        Button print=btn("Печать / PDF",false);bar.addView(print);
        Button close=btn("Закрыть",false);LinearLayout.LayoutParams cl=new LinearLayout.LayoutParams(-2,-2);cl.leftMargin=dp(6);bar.addView(close,cl);
        panel.addView(bar,new LinearLayout.LayoutParams(-1,-2));
        WebView w=makeWebView(true);popupWeb=w;panel.addView(w,new LinearLayout.LayoutParams(-1,0,1));
        print.setOnClickListener(v->{
            PrintManager manager=(PrintManager)getSystemService(PRINT_SERVICE);
            if(manager!=null)manager.print("EMCO Transport",w.createPrintDocumentAdapter("EMCO Transport"),
                    new PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build());
        });
        close.setOnClickListener(v->d.dismiss());d.setContentView(panel);
        d.setOnDismissListener(x->{w.stopLoading();w.destroy();if(popup==d){popup=null;popupWeb=null;}});
        d.show();if(d.getWindow()!=null)d.getWindow().setLayout(-1,-1);
        transport.setWebView(w);message.sendToTarget();
    }
    private boolean allowedPickerUri(Uri u){
        if(u==null||!"content".equals(u.getScheme())||u.getAuthority()==null)return false;
        // Never allow our own private camera provider except the single URI we issued.
        return !u.getAuthority().equals(getPackageName()+".camera");
    }
    @Override protected void onActivityResult(int requestCode,int resultCode,Intent data){
        super.onActivityResult(requestCode,resultCode,data);
        if(requestCode==PICK_FILE||requestCode==PICK_CAMERA){
            ValueCallback<Uri[]> cb=chooseCallback;chooseCallback=null;
            Uri[] result=null;
            if(resultCode==RESULT_OK){
                if(requestCode==PICK_CAMERA&&cameraUri!=null&&cameraFile!=null&&cameraFile.length()>0)result=new Uri[]{cameraUri};
                else if(data!=null&&requestCode==PICK_FILE){
                    ArrayList<Uri> items=new ArrayList<>();
                    if(data.getClipData()!=null){for(int i=0;i<Math.min(50,data.getClipData().getItemCount());i++){
                        Uri u=data.getClipData().getItemAt(i).getUri();if(allowedPickerUri(u))items.add(u);
                    }}else if(allowedPickerUri(data.getData()))items.add(data.getData());
                    if(!items.isEmpty())result=items.toArray(new Uri[0]);
                }
            }
            if(requestCode==PICK_CAMERA){
                if(cameraUri!=null)revokeUriPermission(cameraUri,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                if(result==null&&cameraFile!=null)cameraFile.delete();
                cameraUri=null;cameraFile=null;
            }
            if(cb!=null)cb.onReceiveValue(result);
        } else if(requestCode==SAVE_DOCUMENT){
            File f=pendingFile;pendingFile=null;
            if(f==null){downloading=false;return;}
            if(resultCode!=RESULT_OK||data==null||data.getData()==null){f.delete();downloading=false;return;}
            Uri target=data.getData();
            io.execute(()->{
                try(InputStream in=new java.io.FileInputStream(f);OutputStream out=getContentResolver().openOutputStream(target,"w")){
                    if(out==null)throw new IllegalStateException();
                    copy(in,out,MAX_DOCUMENT);runOnUiThread(()->toast("Документ сохранён."));
                }catch(Exception e){runOnUiThread(()->toast("Не удалось сохранить документ."));}
                finally{f.delete();runOnUiThread(()->downloading=false);}
            });
        }
    }

    private static long copy(InputStream in,OutputStream out,long limit) throws java.io.IOException{
        long n=0;byte[] b=new byte[65536];int k;
        while((k=in.read(b))!=-1){n+=k;if(n>limit)throw new java.io.IOException("File too large");out.write(b,0,k);}return n;
    }
    private static String safeFilename(String disposition,String fallback){
        String name=fallback;
        if(disposition!=null){
            try{
                int ext=disposition.toLowerCase(Locale.ROOT).indexOf("filename*=utf-8''");
                if(ext>=0)name=URLDecoder.decode(disposition.substring(ext+17).split(";",2)[0].trim(),"UTF-8");
                else{
                    java.util.regex.Matcher m=java.util.regex.Pattern.compile("filename=\"?([^\";]+)",java.util.regex.Pattern.CASE_INSENSITIVE).matcher(disposition);
                    if(m.find())name=m.group(1).trim();
                }
            }catch(Exception ignored){}
        }
        name=name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]","_").trim();
        if(name.isEmpty()||name.equals(".")||name.equals(".."))name=fallback;
        if(name.length()>140)name=name.substring(0,140);
        return name;
    }
    private static String fallbackName(String mime){
        switch(mime){
            case "application/pdf":return "EMCO-TTN.pdf";
            case "image/jpeg":return "EMCO-TTN.jpg";
            case "image/png":return "EMCO-TTN.png";
            case "image/webp":return "EMCO-TTN.webp";
            case "application/zip":return "EMCO-backup.zip";
            default:return "EMCO-report.xlsx";
        }
    }
    private void download(String url,String mimeHint,String dispositionHint){
        if(!OriginPolicy.documentDownload(origin,url)){toast("Недопустимый адрес документа.");return;}
        if(downloading){toast("Дождитесь сохранения предыдущего документа.");return;}
        downloading=true;String selectedOrigin=origin;
        String cookie=CookieManager.getInstance().getCookie(url);
        toast("Подготовка документа…");
        io.execute(()->{
            File temp=null;HttpURLConnection con=null;
            try{
                con=(HttpURLConnection)new URL(url).openConnection();
                con.setInstanceFollowRedirects(false);con.setConnectTimeout(15000);con.setReadTimeout(60000);
                con.setRequestProperty("Cache-Control","no-store");
                if(cookie!=null&&!cookie.isEmpty())con.setRequestProperty("Cookie",cookie);
                if(con.getResponseCode()!=200)throw new java.io.IOException("Download rejected");
                String mime=con.getContentType();if(mime==null)mime="";mime=mime.split(";",2)[0].toLowerCase(Locale.ROOT);
                if(!java.util.Arrays.asList("application/pdf","image/jpeg","image/png","image/webp","application/zip",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet").contains(mime))throw new java.io.IOException("Unsupported document");
                String filename=safeFilename(con.getHeaderField("Content-Disposition"),fallbackName(mime));
                File dir=new File(getCacheDir(),"documents");if(!dir.exists()&&!dir.mkdirs())throw new java.io.IOException();
                temp=File.createTempFile("document-",".tmp",dir);
                try(InputStream in=con.getInputStream();FileOutputStream out=new FileOutputStream(temp)){copy(in,out,MAX_DOCUMENT);}
                final File result=temp;final String fileType=mime;final String fileName=filename;
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed()||!origin.equals(selectedOrigin)){result.delete();downloading=false;return;}
                    pendingFile=result;
                    try{
                        Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType(fileType);intent.putExtra(Intent.EXTRA_TITLE,fileName);
                        startActivityForResult(intent,SAVE_DOCUMENT);
                    }catch(Exception e){pendingFile=null;result.delete();downloading=false;toast("Не удалось открыть сохранение файла.");}
                });
            }catch(Exception e){if(temp!=null)temp.delete();runOnUiThread(()->{downloading=false;toast("Не удалось получить документ. Проверьте вход и связь с сервером.");});}
            finally{if(con!=null)con.disconnect();}
        });
    }

    private void cleanupOldCache(){
        long cutoff=System.currentTimeMillis()-24L*60*60*1000;
        for(String sub:new String[]{"camera","documents"}){
            File[] files=new File(getCacheDir(),sub).listFiles();if(files!=null)for(File f:files)if(f.isFile()&&f.lastModified()<cutoff)f.delete();
        }
    }
    @Override public void onBackPressed(){
        if(popup!=null){popup.dismiss();return;}
        if(web!=null&&web.canGoBack()){web.goBack();return;}
        if(web!=null){new AlertDialog.Builder(this).setTitle("EMCO Transport").setItems(new String[]{"Настройки сервера","Закрыть приложение"},(d,i)->{if(i==0)showConnect();else finish();}).setNegativeButton("Отмена",null).show();return;}
        super.onBackPressed();
    }
    @Override protected void onDestroy(){
        if(chooseCallback!=null){chooseCallback.onReceiveValue(null);chooseCallback=null;}
        if(pendingFile!=null)pendingFile.delete();pendingFile=null;
        removeWorkspace();io.shutdownNow();super.onDestroy();
    }
}
