package local.sony.minimalhome;

import android.app.Activity;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaDrm;
import android.os.Bundle;
import android.view.Display;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** Only reads public capabilities. Never reads a DRM device ID or provisioning data. */
public final class DiagnosticsActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        new Thread(() -> {
            JSONObject report = new JSONObject();
            try {
                JSONObject drm = new JSONObject();
                try (MediaDrm widevine = new MediaDrm(UUID.fromString("edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"))) {
                    for (String name : new String[]{"vendor", "version", "securityLevel", "systemId", "description"}) {
                        try { drm.put(name, widevine.getPropertyString(name)); }
                        catch (Exception ex) { drm.put(name, "unavailable: " + ex.getClass().getSimpleName()); }
                    }
                    drm.put("maxHdcpLevel", widevine.getMaxHdcpLevel());
                    drm.put("connectedHdcpLevel", widevine.getConnectedHdcpLevel());
                } catch (Exception ex) { drm.put("error", ex.getClass().getSimpleName()); }
                report.put("widevine", drm);
                JSONArray codecs = new JSONArray();
                for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.ALL_CODECS).getCodecInfos()) {
                    if (info.isEncoder()) continue;
                    for (String type : info.getSupportedTypes()) {
                        if (!type.startsWith("video/")) continue;
                        JSONObject item = new JSONObject();
                        item.put("name", info.getName());
                        item.put("type", type);
                        item.put("hardwareAccelerated", info.isHardwareAccelerated());
                        item.put("softwareOnly", info.isSoftwareOnly());
                        MediaCodecInfo.CodecCapabilities caps = info.getCapabilitiesForType(type);
                        item.put("secure", caps.isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_SecurePlayback));
                        MediaCodecInfo.VideoCapabilities video = caps.getVideoCapabilities();
                        if (video != null) {
                            item.put("widths", video.getSupportedWidths().toString());
                            item.put("heights", video.getSupportedHeights().toString());
                            item.put("4k30", video.areSizeAndRateSupported(3840, 2160, 30));
                            item.put("4k60", video.areSizeAndRateSupported(3840, 2160, 60));
                        }
                        codecs.put(item);
                    }
                }
                report.put("videoDecoders", codecs);
                Display display = getWindowManager().getDefaultDisplay();
                report.put("hdrTypes", new JSONArray(display.getHdrCapabilities().getSupportedHdrTypes()));
                JSONArray modes = new JSONArray();
                for (Display.Mode mode : display.getSupportedModes()) modes.put(mode.toString());
                report.put("displayModes", modes);
                JSONArray packages = new JSONArray();
                PackageManager pm = getPackageManager();
                for (PackageInfo info : pm.getInstalledPackages(PackageManager.GET_PERMISSIONS | PackageManager.GET_SERVICES
                        | PackageManager.GET_PROVIDERS | PackageManager.GET_RECEIVERS | PackageManager.GET_ACTIVITIES)) {
                    JSONObject item = new JSONObject();
                    item.put("package", info.packageName);
                    item.put("label", info.applicationInfo.loadLabel(pm).toString());
                    item.put("version", info.versionName);
                    item.put("versionCode", info.getLongVersionCode());
                    item.put("uid", info.applicationInfo.uid);
                    item.put("flags", info.applicationInfo.flags);
                    item.put("enabled", info.applicationInfo.enabled);
                    item.put("sourceDir", info.applicationInfo.sourceDir);
                    item.put("permissions", new JSONArray(info.requestedPermissions == null ? new String[0] : info.requestedPermissions));
                    packages.put(item);
                }
                report.put("packages", packages);
                File directory = getExternalFilesDir(null);
                if (directory == null) throw new IllegalStateException("External files unavailable");
                try (FileOutputStream file = new FileOutputStream(new File(directory, "capabilities.json"))) {
                    file.write(report.toString(2).getBytes(StandardCharsets.UTF_8));
                }
            } catch (Exception ex) {
                android.util.Log.e("SonyCapabilities", "Capability query failed", ex);
            }
            runOnUiThread(() -> {
                finish();
                android.os.Process.killProcess(android.os.Process.myPid());
            });
        }, "capability-query").start();
    }
}
