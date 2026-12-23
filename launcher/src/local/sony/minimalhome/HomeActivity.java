package local.sony.minimalhome;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.tv.TvContract;
import android.media.tv.TvInputInfo;
import android.media.tv.TvInputManager;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.List;

/** Local TV home: no networking, analytics, services, storage or periodic tasks. */
public final class HomeActivity extends Activity {
    private final int background = Color.rgb(13, 18, 26);
    private final int card = Color.rgb(28, 36, 48);
    private final int focus = Color.rgb(119, 211, 209);
    private boolean globalAvailable;
    private boolean spotifyAvailable;
    private boolean vlcAvailable;
    private final List<Button> buttons = new ArrayList<>();

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(56), dp(36), dp(56), dp(36));
        root.setBackgroundColor(background);
        TextView title = new TextView(this);
        title.setText("极简影音");
        title.setTextSize(32);
        title.setTextColor(Color.WHITE);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        root.addView(title);
        TextView subtitle = new TextView(this);
        subtitle.setText("选择应用，开始观看");
        subtitle.setTextSize(16);
        subtitle.setTextColor(Color.rgb(158, 174, 193));
        subtitle.setPadding(0, dp(10), 0, dp(28));
        root.addView(subtitle);
        globalAvailable = isInstalled("local.sony.globaltv");
        spotifyAvailable = isInstalled("com.spotify.tv.android");
        vlcAvailable = isInstalled("org.videolan.vlc");
        String[] allLabels = {"全球电视", "YouTube", "Netflix", "Spotify", "电视节目", "信号源", "文件管理器", "Emotn Store", "U盘电影 · VLC", "sing-box", "系统设置"};
        String[] allPackages = {"local.sony.globaltv", "com.google.android.youtube.tv", "com.netflix.ninja", "com.spotify.tv.android", "com.sony.dtv.tvx", "", "com.alphainventor.filemanager", "com.overseas.store.appstore", "org.videolan.vlc", "io.nekohasekai.sfa", ""};
        List<String> labels = new ArrayList<>();
        List<String> packages = new ArrayList<>();
        for (int i = 0; i < allLabels.length; i++) {
            if (allPackages[i].equals("local.sony.globaltv") && !globalAvailable) continue;
            if (allPackages[i].equals("com.spotify.tv.android") && !spotifyAvailable) continue;
            if (allPackages[i].equals("org.videolan.vlc") && !vlcAvailable) continue;
            labels.add(allLabels[i]);
            packages.add(allPackages[i]);
        }
        final int columns = labels.size() == 9 ? 3 : 4;
        final int rows = (labels.size() + columns - 1) / columns;
        for (int row = 0; row < rows; row++) {
            LinearLayout line = new LinearLayout(this);
            line.setOrientation(LinearLayout.HORIZONTAL);
            for (int col = 0; col < columns; col++) {
                final int index = row * columns + col;
                if (index >= labels.size()) {
                    line.addView(new View(this), new LinearLayout.LayoutParams(0, 0, 1));
                    continue;
                }
                Button button = new Button(this);
                button.setId(100 + index);
                button.setText(labels.get(index));
                button.setTextSize(20);
                button.setAllCaps(false);
                button.setGravity(Gravity.CENTER);
                button.setFocusable(true);
                button.setFocusableInTouchMode(true);
                button.setContentDescription(labels.get(index));
                style(button, false);
                button.setOnFocusChangeListener((v, hasFocus) -> style(button, hasFocus));
                button.setOnClickListener(v -> {
                    if (labels.get(index).equals("信号源")) chooseInput();
                    else if (labels.get(index).equals("系统设置")) open(new Intent(Settings.ACTION_SETTINGS));
                    else launch(packages.get(index));
                });
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, dp(rows > 2 ? 92 : 114), 1);
                params.setMargins(dp(6), dp(6), dp(6), dp(6));
                line.addView(button, params);
                buttons.add(button);
            }
            root.addView(line);
        }
        for (int i = 0; i < buttons.size(); i++) {
            Button b = buttons.get(i);
            b.setNextFocusLeftId(100 + (i % columns == 0 ? i : i - 1));
            b.setNextFocusRightId(100 + (i % columns == columns - 1 || i == buttons.size() - 1 ? i : i + 1));
            b.setNextFocusUpId(100 + (i < columns ? i : i - columns));
            b.setNextFocusDownId(100 + (i + columns >= buttons.size() ? i : i + columns));
        }
        setContentView(root);
        buttons.get(0).requestFocus();
    }

    private boolean isInstalled(String packageName) {
        try { getPackageManager().getApplicationInfo(packageName, 0); return true; }
        catch (android.content.pm.PackageManager.NameNotFoundException absent) { return false; }
    }

    @Override public void onResume() {
        super.onResume();
        if (globalAvailable != isInstalled("local.sony.globaltv")
            || spotifyAvailable != isInstalled("com.spotify.tv.android")
            || vlcAvailable != isInstalled("org.videolan.vlc")) recreate();
    }

    private void style(Button button, boolean selected) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(selected ? focus : card);
        shape.setCornerRadius(dp(14));
        button.setBackground(shape);
        button.setTextColor(selected ? background : Color.WHITE);
        button.setTypeface(Typeface.DEFAULT, selected ? Typeface.BOLD : Typeface.NORMAL);
    }

    private void launch(String packageName) {
        Intent intent = getPackageManager().getLeanbackLaunchIntentForPackage(packageName);
        if (intent == null) intent = getPackageManager().getLaunchIntentForPackage(packageName);
        if (intent == null) {
            Toast.makeText(this, "应用尚未安装或已停用", Toast.LENGTH_LONG).show();
            return;
        }
        open(intent);
    }

    private void open(Intent intent) {
        try { startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
        catch (ActivityNotFoundException | SecurityException ex) {
            Toast.makeText(this, "暂时无法打开，请从系统设置检查", Toast.LENGTH_LONG).show();
        }
    }

    private void chooseInput() {
        TvInputManager manager = (TvInputManager) getSystemService(TV_INPUT_SERVICE);
        if (manager == null) { launch("com.sony.dtv.tvx"); return; }
        List<TvInputInfo> inputs = new ArrayList<>();
        List<String> labels = new ArrayList<>();
        for (TvInputInfo info : manager.getTvInputList()) {
            if (info.isPassthroughInput() && !info.isHidden(this)) {
                inputs.add(info);
                CharSequence custom = info.loadCustomLabel(this);
                labels.add((custom != null ? custom : info.loadLabel(this)).toString());
            }
        }
        if (inputs.isEmpty()) { launch("com.sony.dtv.tvx"); return; }
        new AlertDialog.Builder(this).setTitle("信号源")
            .setItems(labels.toArray(new String[0]), (dialog, index) ->
                open(new Intent(Intent.ACTION_VIEW, TvContract.buildChannelUriForPassthroughInput(inputs.get(index).getId()))))
            .setNegativeButton("取消", null).show();
    }

    @Override public void onBackPressed() { /* Home stays visible. */ }
}
