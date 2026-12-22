// Writes tests/fixtures/java-serialisation/fixture.hex: a Java object stream with the cases
// test_harmony_1000_config.py checks the reader and writer against. Regenerate with
//   javac Fixture.java && java Fixture > fixture.hex

import java.io.*;
import java.util.*;

public class Fixture {
    static class Ext implements Externalizable {
        private static final long serialVersionUID = 7L;
        int n; String s; Object o;
        public Ext() {}
        Ext(int n, String s, Object o) { this.n = n; this.s = s; this.o = o; }
        public void writeExternal(ObjectOutput out) throws IOException {
            out.writeInt(n); out.writeUTF(s); out.write(new byte[3000]); out.writeObject(o);
        }
        public void readExternal(ObjectInput in) throws IOException, ClassNotFoundException {}
    }
    static class Base implements Serializable {
        private static final long serialVersionUID = 1L;
        int a = 5; String label = "base";
    }
    static class Custom extends Base {
        private static final long serialVersionUID = 2L;
        double d = 1.5; float f = -0.25f; long j = -2L; boolean z = true; char c = 'x';
        short sh = -3; byte b = -4; int[] ints = {1, -2, 3}; Object shared;
        private void writeObject(ObjectOutputStream out) throws IOException {
            out.defaultWriteObject(); out.writeShort(9); out.writeObject("after");
        }
    }
    public static void main(String[] args) throws Exception {
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        ObjectOutputStream out = new ObjectOutputStream(buf);
        String shared = "shared \u0000 nul 😀 café";
        Custom c = new Custom(); c.shared = shared;
        HashMap m = new HashMap(); m.put("k", new Integer(42)); m.put("list", new ArrayList(Arrays.asList(new Object[]{shared, null, c})));
        out.writeObject(new Ext(-1, shared, m));
        out.writeObject(new String[]{"a", shared, null});
        out.writeObject(c);
        out.writeInt(77);
        out.close();
        StringBuilder sb = new StringBuilder();
        for (byte x : buf.toByteArray()) sb.append(String.format("%02x", x));
        System.out.println(sb);
    }
}
