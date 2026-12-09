package com.nokia.mid.sound;

/* Nokia UI sound with states and listener but no sound, like go1.SilentPlayer:
   play() goes to SOUND_PLAYING and back to SOUND_STOPPED at once. */
public class Sound {
    public static final int SOUND_PLAYING = 0;
    public static final int SOUND_STOPPED = 1;
    public static final int SOUND_UNINITIALIZED = 3;
    public static final int FORMAT_TONE = 1;
    public static final int FORMAT_WAV = 5;

    private int state = SOUND_UNINITIALIZED, gain = 255;
    private SoundListener listener;

    public Sound(byte[] data, int type) {
        init(data, type);
    }

    public Sound(int freq, long duration) {
        init(freq, duration);
    }

    public static int getConcurrentSoundCount(int type) {
        return 1;
    }

    public static int[] getSupportedFormats() {
        return new int[] {FORMAT_TONE, FORMAT_WAV};
    }

    public void init(byte[] data, int type) {
        if (data == null) throw new NullPointerException();
        if (type != FORMAT_TONE && type != FORMAT_WAV) throw new IllegalArgumentException();
        stop();
        state = SOUND_STOPPED;
    }

    public void init(int freq, long duration) {
        if (freq < 0 || duration < 0) throw new IllegalArgumentException();
        stop();
        state = SOUND_STOPPED;
    }

    private void change(int next) {
        if (state == next) return;
        state = next;
        if (listener != null) listener.soundStateChanged(this, next);
    }

    public void play(int loop) {
        if (loop < 0) throw new IllegalArgumentException();
        if (state == SOUND_UNINITIALIZED) return;
        change(SOUND_PLAYING);
        change(SOUND_STOPPED);
    }

    public void resume() {}

    public void stop() {
        if (state == SOUND_PLAYING) change(SOUND_STOPPED);
    }

    public void release() {
        stop();
        state = SOUND_UNINITIALIZED;
    }

    public int getState() {
        return state;
    }

    public void setGain(int gain) {
        this.gain = gain < 0 ? 0 : gain > 255 ? 255 : gain;
    }

    public int getGain() {
        return gain;
    }

    public void setSoundListener(SoundListener listener) {
        this.listener = listener;
    }
}
