package go1;

import java.io.InputStream;
import java.util.Hashtable;
import javax.microedition.lcdui.Display;
import javax.microedition.midlet.MIDlet;

/* Starts MIDlet-1 from the manifest and runs the MIDP event loop. */
public final class Launcher {
    private static final Hashtable properties = new Hashtable();
    private static MIDlet midlet;
    static boolean exiting;
    private static boolean byPlatform;
    private static int screenWidth, screenHeight;

    private Launcher() {}

    public static String getProperty(String key) {
        return (String) properties.get(key);
    }

    /* notifyDestroyed: the MIDlet has already cleaned up, destroyApp is not called. */
    public static void exit() {
        exiting = true;
        Events.post(Events.REPAINT, 0);
    }

    /* The red key: the platform ends the MIDlet, which gets destroyApp(true) first. */
    public static void platformExit() {
        byPlatform = true;
        exiting = true;
    }

    /* Ends the VM even if MIDlet threads are still running. */
    private static native void halt();

    /* The screen the JAR's pictures were made for (width << 16 | height), 0 for ours. */
    private static native int gameScreen();

    /* The screen a game was made for, when smaller than ours: 0 for ours. */
    public static int screenWidth() { return screenWidth; }
    public static int screenHeight() { return screenHeight; }

    /* From Nokia-MIDlet-Original-Display-Size ("128,160"), otherwise from a
       full-screen picture in the JAR (jar_small_screen in jar.c). Only narrower
       screens count: a 176x208 game runs on the whole screen. */
    private static void findScreen() {
        if (size(getProperty("Nokia-MIDlet-Original-Display-Size"))) return;
        int packed = gameScreen();
        if (packed != 0 && (packed >>> 16) < Display.WIDTH) {
            screenWidth = packed >>> 16;
            screenHeight = packed & 0xffff;
        }
    }

    /* "128,160", spaces allowed. */
    private static boolean size(String text) {
        if (text == null) return false;
        int comma = text.indexOf(',');
        if (comma < 0) return false;
        int w, h;
        try {
            w = Integer.parseInt(text.substring(0, comma).trim());
            h = Integer.parseInt(text.substring(comma + 1).trim());
        } catch (NumberFormatException e) {
            return false;
        }
        if (w < 64 || h < 64 || w >= Display.WIDTH || h > Display.HEIGHT) return false;
        screenWidth = w;
        screenHeight = h;
        return true;
    }

    private static void readManifest() throws Exception {
        InputStream in = Launcher.class.getResourceAsStream("/META-INF/MANIFEST.MF");
        if (in == null) return;
        byte[] buffer = new byte[in.available()];
        int n = 0;
        while (n < buffer.length) {
            int r = in.read(buffer, n, buffer.length - n);
            if (r < 0) break;
            n += r;
        }
        String text = new String(buffer, 0, n, "UTF-8");
        String key = null;
        StringBuffer value = new StringBuffer();
        int start = 0;
        while (start < text.length()) {
            int end = text.indexOf('\n', start);
            if (end < 0) end = text.length();
            String line = text.substring(start, end);
            if (line.endsWith("\r")) line = line.substring(0, line.length() - 1);
            start = end + 1;
            if (line.startsWith(" ") && key != null) {
                value.append(line.substring(1));
                continue;
            }
            if (key != null) properties.put(key, value.toString().trim());
            key = null;
            int colon = line.indexOf(':');
            if (colon > 0) {
                key = line.substring(0, colon).trim();
                value = new StringBuffer(line.substring(colon + 1));
            }
        }
        if (key != null) properties.put(key, value.toString().trim());
    }

    public static void main(String[] args) throws Exception {
        readManifest();
        findScreen();
        String entry = getProperty("MIDlet-1");
        if (entry == null) throw new IllegalStateException("No MIDlet-1 in the manifest");
        String className = entry.substring(entry.lastIndexOf(',') + 1).trim();
        midlet = (MIDlet) Class.forName(className).newInstance();
        Display display = Display.getDisplay(midlet);
        display.go1Attach();
        midlet.go1Start();
        display.run();
        try {
            if (byPlatform) midlet.go1Destroy();
        } finally {
            halt();
        }
    }

    public static boolean isExiting() {
        return exiting;
    }
}
