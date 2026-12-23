import java.net.HttpURLConnection;
import java.net.URL;
import java.net.Proxy;
import java.io.InputStream;
import org.json.JSONObject;

/** One-shot shell diagnostic: no service, credentials, or persistent background work. */
public final class SonyNetworkProbe {
    public static void main(String[] args) throws Exception {
        String[] targets = args.length == 0 ? new String[] {
            "https://www.gstatic.com/generate_204", "https://www.youtube.com",
            "https://www.netflix.com", "https://www.emotn.com", "http://192.168.0.1"
        } : args;
        for (String target : targets) {
            long start = System.nanoTime();
            JSONObject result = new JSONObject().put("target", target);
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) new URL(target).openConnection(Proxy.NO_PROXY);
                connection.setConnectTimeout(12000);
                connection.setReadTimeout(12000);
                connection.setInstanceFollowRedirects(false);
                connection.setRequestProperty("User-Agent", "SonyTV-NetworkCheck/1.0");
                result.put("status", connection.getResponseCode());
                InputStream stream = connection.getResponseCode() < 400 ? connection.getInputStream() : connection.getErrorStream();
                int bytes = 0;
                if (stream != null) {
                    try (InputStream input = stream) {
                        byte[] buffer = new byte[4096];
                        int size = input.read(buffer);
                        if (size > 0) bytes = size;
                    }
                }
                result.put("bytes_sampled", bytes);
            } catch (Exception error) {
                result.put("error", error.getClass().getSimpleName());
            } finally {
                if (connection != null) connection.disconnect();
            }
            result.put("elapsed_ms", (System.nanoTime() - start) / 1000000L);
            System.out.println(result.toString());
        }
    }
}
