package ru.emcotransport.mobile;

import java.net.URI;
import java.util.Locale;

/** No automatic discovery or arbitrary HTTP hosts. The user selects one server. */
public final class OriginPolicy {
    private OriginPolicy() {}
    public static String normalize(String text) {
        try {
            String input = text.trim();
            if (!input.contains("://")) input = "http://" + input;
            URI u = new URI(input);
            String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
            String host = u.getHost();
            if ((!scheme.equals("https") && !scheme.equals("http")) || host == null
                || u.getRawUserInfo() != null || u.getRawQuery() != null || u.getRawFragment() != null
                || !(u.getRawPath().isEmpty() || u.getRawPath().equals("/"))
                || u.getPort() == 0 || u.getPort() > 65535) throw new IllegalArgumentException();
            host = host.toLowerCase(Locale.ROOT);
            if (scheme.equals("http") && !privateIpv4(host)) {
                throw new IllegalArgumentException("Для HTTP укажите локальный IP (10.x.x.x, 172.16–31.x.x или 192.168.x.x). Для других адресов нужен HTTPS.");
            }
            int port = u.getPort();
            if ((scheme.equals("http") && port == 80) || (scheme.equals("https") && port == 443)) port = -1;
            return new URI(scheme, null, host, port, null, null, null).toASCIIString();
        } catch (IllegalArgumentException ex) {
            if (ex.getMessage() != null && ex.getMessage().startsWith("Для HTTP")) throw ex;
            throw new IllegalArgumentException("Введите адрес сервера, например http://192.168.1.10:8080");
        } catch (Exception ex) {
            throw new IllegalArgumentException("Введите адрес сервера, например http://192.168.1.10:8080");
        }
    }
    private static boolean privateIpv4(String host) {
        String[] parts = host.split("\\.", -1);
        if (parts.length != 4) return false;
        int[] nums = new int[4];
        for (int i=0;i<4;i++) {
            if (!parts[i].matches("0|[1-9][0-9]{0,2}")) return false;
            nums[i] = Integer.parseInt(parts[i]);
            if (nums[i] > 255) return false;
        }
        return nums[0] == 10 || (nums[0] == 172 && nums[1] >= 16 && nums[1] <= 31)
                || (nums[0] == 192 && nums[1] == 168);
    }
    private static int effectivePort(URI u) {
        return u.getPort() == -1 ? ("https".equalsIgnoreCase(u.getScheme()) ? 443 : 80) : u.getPort();
    }
    public static boolean sameOrigin(String origin, String url) {
        try {
            URI a = new URI(origin), b = new URI(url);
            return b.getHost() != null && b.getRawUserInfo() == null && a.getScheme().equalsIgnoreCase(b.getScheme())
                && a.getHost().equalsIgnoreCase(b.getHost()) && effectivePort(a) == effectivePort(b);
        } catch (Exception e) { return false; }
    }
    public static boolean documentDownload(String origin, String url) {
        if (!sameOrigin(origin,url)) return false;
        try {
            String p = new URI(url).getPath();
            return p.equals("/api/export") || p.matches("/api/requests/[0-9]+/ttn/[0-9]+")
                || p.matches("/api/backups/(auto|manual)-[0-9-]+-[a-f0-9]{6}\\.zip");
        } catch (Exception e) { return false; }
    }
}
