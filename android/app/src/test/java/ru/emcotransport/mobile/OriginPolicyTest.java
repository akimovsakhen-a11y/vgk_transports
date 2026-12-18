package ru.emcotransport.mobile;
import org.junit.Test;
import static org.junit.Assert.*;
public class OriginPolicyTest {
    @Test public void acceptsLocalAndHttps(){
        assertEquals("http://192.168.10.20:8080",OriginPolicy.normalize("192.168.10.20:8080"));
        assertEquals("http://10.2.3.4",OriginPolicy.normalize("http://10.2.3.4:80/"));
        assertEquals("https://server.example",OriginPolicy.normalize("HTTPS://SERVER.EXAMPLE:443/"));
        assertTrue(OriginPolicy.sameOrigin("https://server.example","https://server.example:443/api/me"));
    }
    @Test public void rejectsUnsafeOrigins(){
        for(String bad:new String[]{"http://8.8.8.8:8080","http://172.32.0.1","http://192.168.01.3","http://example.com","file:///tmp/x","https://user:pass@example.com","https://example.com/path","https://example.com?x=1","https://example.com:65536"}){
            try { OriginPolicy.normalize(bad); fail(bad); } catch(IllegalArgumentException expected){}
        }
        assertFalse(OriginPolicy.sameOrigin("http://192.168.10.20:8080","http://192.168.10.20:8081/"));
        assertFalse(OriginPolicy.sameOrigin("https://server.example","http://server.example"));
        assertFalse(OriginPolicy.sameOrigin("https://server.example","https://server.example.evil/api/me"));
    }
    @Test public void downloadsOnlySupportedRoutes(){
        String o="http://10.1.2.3:8080";
        assertTrue(OriginPolicy.documentDownload(o,o+"/api/export?from=2026-12-01"));
        assertTrue(OriginPolicy.documentDownload(o,o+"/api/requests/123/ttn/0"));
        assertTrue(OriginPolicy.documentDownload(o,o+"/api/backups/manual-2026-12-19-123456-abc123.zip"));
        assertFalse(OriginPolicy.documentDownload(o,o+"/api/me"));
        assertFalse(OriginPolicy.documentDownload(o,"https://external.example/api/export"));
    }
}
