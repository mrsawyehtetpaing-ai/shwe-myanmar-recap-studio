package com.mrsawyehtetpaing.shwemyanmarrecap;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/** Sec-MS-GEC v2 token, ported from edge-tts 7.4.3 drm.py (rany2/edge-tts). */
public final class EdgeGec {
    private EdgeGec() {}
    public static volatile long clockSkewSeconds = 0;
    private static final int[] INITIAL = {(int)0x6A09E667L, (int)0xBB67AE85L, (int)0x3C6EF372L, (int)0xA54FF53AL, (int)0x510E527FL, (int)0x9B05688CL, (int)0x1F83D9ABL, (int)0x5BE0CD19L};
    private static final int[] STATE = {(int)0xFD9FBEA2L, (int)0x91243CE7L, (int)0xBE499094L, (int)0xCD2E1E0AL, (int)0x6C006F49L, (int)0x04BD35ABL, (int)0xFEB0A7E4L, (int)0x03EFFBD2L};
    private static final int[] SCHEDULE = {(int)0xEB24BF9EL, (int)0x1558691FL, (int)0xA0C09EE2L, (int)0x0CFA32BAL, (int)0xA622EE8CL, (int)0xD1DD9491L, (int)0xC0DD25A0L, (int)0xF9E70AB6L, (int)0xF0C31573L, (int)0x7058CE4EL, (int)0x7188E606L, (int)0x00E5AB33L, (int)0xD258B060L, (int)0x72766564L};
    private static final int[] ROUNDS = {(int)0x428A2F98L, (int)0x71374491L, (int)0xB5C0FBCFL, (int)0xE9B5DBA5L, (int)0x3956C25BL, (int)0x59F111F1L, (int)0x923F82A4L, (int)0xAB1C5ED5L, (int)0xD807AA98L, (int)0x12835B01L, (int)0x243185BEL, (int)0x550C7DC3L, (int)0x72BE5D74L, (int)0x80DEB1FEL, (int)0x9BDC06A7L, (int)0xC19BF174L, (int)0xE49B69C1L, (int)0xEFBE4786L, (int)0x0FC19DC6L, (int)0x240CA1CCL, (int)0x2DE92C6FL, (int)0x4A7484AAL, (int)0x5CB0A9DCL, (int)0x76F988DAL, (int)0x983E5152L, (int)0xA831C66DL, (int)0xB00327C8L, (int)0xBF597FC7L, (int)0xC6E00BF3L, (int)0xD5A79147L, (int)0x06CA6351L, (int)0x14292967L, (int)0x27B70A85L, (int)0x2E1B2138L, (int)0x4D2C6DFCL, (int)0x53380D13L, (int)0x650A7354L, (int)0x766A0ABBL, (int)0x81C2C92EL, (int)0x92722C85L, (int)0xA2BFE8A1L, (int)0xA81A664BL, (int)0xC24B8B70L, (int)0xC76C51A3L, (int)0xD192E819L, (int)0xD6990624L, (int)0xF40E3585L, (int)0x106AA070L, (int)0x19A4C116L, (int)0x1E376C08L, (int)0x2748774CL, (int)0x34B0BCB5L, (int)0x391C0CB3L, (int)0x4ED8AA4AL, (int)0x5B9CCA4FL, (int)0x682E6FF3L, (int)0x748F82EEL, (int)0x78A5636FL, (int)0x84C87814L, (int)0x8CC70208L, (int)0x90BEFFFAL, (int)0xA4506CEBL, (int)0xBEF9A3F7L, (int)0xC67178F2L};
    private static final int[] BLOCK = {(int)0x428A2F98L, (int)0x71374491L, (int)0xB5C0FBCFL, (int)0xE9B5DBA5L, (int)0x3956C25BL, (int)0x59F111F1L, (int)0x923F82A4L, (int)0xAB1C5ED5L, (int)0xD807AA98L, (int)0x12835B01L, (int)0x243185BEL, (int)0x550C7DC3L, (int)0x72BE5D74L, (int)0x80DEB1FEL, (int)0xC9DC06A7L, (int)0xC19BF174L, (int)0xE49B69C1L, (int)0xEFBE4786L, (int)0x0FC19DC6L, (int)0x240CA1CCL, (int)0x2DE92C6FL, (int)0x4A7484AAL, (int)0x5CB0A9DCL, (int)0x76F988DAL, (int)0x983E5152L, (int)0xA831C66DL, (int)0xB00327C8L, (int)0xBF597FC7L, (int)0xC6E00BF3L, (int)0xD5A79147L, (int)0x06CA6351L, (int)0x14292967L, (int)0x27B70A85L, (int)0x2E1B2138L, (int)0x4D2C6DFCL, (int)0x53380D13L, (int)0x650A7354L, (int)0x766A0ABBL, (int)0x81C2C92EL, (int)0x92722C85L, (int)0xA2BFE8A1L, (int)0xA81A664BL, (int)0xC24B8B70L, (int)0xC76C51A3L, (int)0xD192E819L, (int)0xD6990624L, (int)0xF40E3585L, (int)0x106AA070L, (int)0x19A4C116L, (int)0x1E376C08L, (int)0x2748774CL, (int)0x34B0BCB5L, (int)0x391C0CB3L, (int)0x4ED8AA4AL, (int)0x5B9CCA4FL, (int)0x682E6FF3L, (int)0x748F82EEL, (int)0x78A5636FL, (int)0x84C87814L, (int)0x8CC70208L, (int)0x90BEFFFAL, (int)0xA4506CEBL, (int)0xBEF9A3F7L, (int)0xC67178F2L};
    private static final int[][] CS64 = {{(int)0xE82E91B1L,(int)0xB32700D0L}, {(int)0x44DE24C6L,(int)0x88DFF51DL}, {(int)0x3BEB65BCL,(int)0x29514038L}, {(int)0xC89C5933L,(int)0xB328CBDFL}, {(int)0x8D1EC211L,(int)0xD405B4D5L}, {(int)0x314EF5D5L,(int)0x26E55F3CL}, {(int)0xE92491B1L,(int)0x607801C6L}, {(int)0xF0A5B9D5L,(int)0x82B2C1FBL}, {(int)0x06064CF3L,(int)0xFA51A3DAL}, {(int)0xDA79FA60L,(int)0x207CC464L}, {(int)0xBED20560L,(int)0x3C3C74F3L}, {(int)0x89F9C9F8L,(int)0xD2D14B61L}, {(int)0x35FA38C6L,(int)0xBB04A2C1L}, {(int)0xCB49E3C6L,(int)0xC5626167L}};

    private static int rol16(int v){ return (v<<16)|(v>>>16); }
    private static int sigma0(int v){ return (v>>>7)^(v<<25)^(v>>>18)^(v<<14)^(v>>>3); }
    private static int sigma1(int v){ return (v>>>17)^(v<<15)^(v>>>19)^(v<<13)^(v>>>10); }
    private static int rotr(int v,int n){ return (v>>>n)|(v<<(32-n)); }

    private static int[] shaRounds(int[] state, int[] words, int firstRound){
        int a=state[0],b=state[1],c=state[2],d=state[3],e=state[4],f=state[5],g=state[6],h=state[7];
        int[] k = (firstRound==14)?BLOCK:ROUNDS;
        for(int i=firstRound;i<64;i++){
            int t1=h+(rotr(e,6)^rotr(e,11)^rotr(e,25))+(g^(e&(f^g)))+k[i]+words[i];
            int t2=(rotr(a,2)^rotr(a,13)^rotr(a,22))+((a&b)|(c&(a|b)));
            h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
        }
        return new int[]{a,b,c,d,e,f,g,h};
    }
    private static void expand(int[] words,int first){
        for(int i=first;i<64;i++){
            words[i]=sigma1(words[i-2])+words[i-7]+sigma0(words[i-15])+words[i-16];
        }
    }
    private static int[] shaInit(byte[] data){
        int[] words=new int[64];
        words[14]=((data[0]&0xff)<<16)|((data[1]&0xff)<<8)|(data[2]&0xff);
        words[15]=((data[3]&0xff)<<24)|((data[4]&0xff)<<16)|((data[5]&0xff)<<8)|(data[6]&0xff);
        for(int i=16;i<30;i++){
            int v=SCHEDULE[i-16];
            if(i-2>=14) v += (i==16)? (sigma1(words[i-2])^0x000B92C0) : sigma1(words[i-2]);
            if(i-7>=14) v += words[i-7];
            if(i-15>=14) v += (i==29)? (sigma0(words[i-15])^0x059C0B80) : sigma0(words[i-15]);
            words[i]=v;
        }
        words[30]=sigma1(words[28])+words[23]+sigma0(words[15])+words[14]+(int)0xC9DC06A7L-ROUNDS[14];
        expand(words,31);
        int[] working=shaRounds(STATE,words,14);
        int[] out=new int[8];
        for(int i=0;i<8;i++) out[i]=INITIAL[i]+working[i];
        return out;
    }
    private static byte[] shaDigest(byte[] data){
        int length=57+data.length;
        int rem=data.length-7;
        int padZeros=(55-length)%64; if(padZeros<0) padZeros+=64;
        byte[] padded=new byte[rem+1+padZeros+8];
        System.arraycopy(data,7,padded,0,rem);
        padded[rem]=(byte)0x80;
        long bits=(long)length*8;
        for(int i=0;i<8;i++) padded[padded.length-1-i]=(byte)(bits>>>(8*i));
        int[] state=shaInit(data);
        for(int off=0;off<padded.length;off+=64){
            int[] words=new int[64];
            for(int i=0;i<16;i++){
                int j=off+i*4;
                words[i]=((padded[j]&0xff)<<24)|((padded[j+1]&0xff)<<16)|((padded[j+2]&0xff)<<8)|(padded[j+3]&0xff);
            }
            expand(words,16);
            int[] working=shaRounds(state,words,0);
            for(int i=0;i<8;i++) state[i]+=working[i];
        }
        byte[] out=new byte[32];
        for(int i=0;i<8;i++) for(int j=0;j<4;j++) out[i*4+j]=(byte)(state[i]>>>(24-8*j));
        return out;
    }
    private static int leInt(byte[] d,int off){
        return (d[off]&0xff)|((d[off+1]&0xff)<<8)|((d[off+2]&0xff)<<16)|((d[off+3]&0xff)<<24);
    }
    private static int[] cs64(byte[] data, byte[] digest){
        int keyA=leInt(digest,0)|1, keyB=leInt(digest,4)|1;
        int[] factors={keyA*(int)0x82893933L, keyB*(int)0x82893933L};
        List<Integer> terms=new ArrayList<>(), offsets=new ArrayList<>();
        for(int i=0;i<CS64.length;i++){ terms.add(CS64[i][0]*factors[i%2]); offsets.add(CS64[i][1]); }
        // words of b"\x00"+data, LE, even count
        byte[] wd=new byte[data.length+1]; System.arraycopy(data,0,wd,1,data.length);
        int wc=(wd.length+3)/4; if(wc%2==1) wc++;
        for(int index=0;index<wc;index++){
            int word=0;
            for(int j=0;j<4;j++){ int p=index*4+j; if(p<wd.length) word|=(wd[p]&0xff)<<(8*j); }
            int term=word*(index%2==0?keyA:keyB);
            int offset=rol16(word)*(index%2==0?(int)0xEF0569FBL:(int)0xC31713DBL);
            if(index==0){ term+=(int)0xF2F90B1AL*factors[0]; offset+=(int)0x0B1A0000L; }
            terms.add(term); offsets.add(offset);
        }
        int swapAcc=0,swapLast=0,state=0,acc=0;
        for(int i=0;i<terms.size();i+=2){
            int x=terms.get(i), y=terms.get(i+1);
            int t=rol16(offsets.get(i)+x);
            int q=t*(int)0x76F50F34L;
            swapAcc+=rol16(q)*(int)0xC3EFEA97L+q;
            t=rol16(offsets.get(i+1)+y);
            q=t*(int)0x1881CE3CL;
            swapLast=rol16(q)*(int)0x35BD1EC9L+q;
            swapAcc+=swapLast;
            state=state*keyA+x;
            state=rol16(state)*(int)0xCF98B111L;
            state=rol16(state)*(int)0x87085B9FL;
            state=rol16(state)*(int)0x12CEB96DL;
            state=rol16(state)*(int)0x257E1D83L;
            acc+=state;
            t=state*keyB+y;
            t=rol16(t)*(int)0xA27416F5L;
            t=rol16(t)*(int)0xD38396FFL;
            state=rol16(rol16(t)*(int)0x7C932B89L)*(int)0xBFA49F69L;
            acc+=state;
        }
        return new int[]{swapLast^state, swapAcc^acc};
    }
    private static String hex(byte[] b){
        StringBuilder sb=new StringBuilder();
        for(byte x:b) sb.append(String.format("%02X",x));
        return sb.toString();
    }
    public static String generate(String token, long unixSeconds){
        long ticks=unixSeconds+11644473600L;
        ticks-=ticks%300;
        ticks*=10000000L;
        byte[] data=(ticks+token).getBytes(StandardCharsets.US_ASCII);
        byte[] digest=shaDigest(data);
        int[] cs=cs64(data,digest);
        byte[] csBytes=new byte[8];
        for(int i=0;i<2;i++) for(int j=0;j<4;j++) csBytes[i*4+j]=(byte)(cs[i]>>>(8*j));
        return hex(csBytes)+"-"+hex(digest);
    }
    public static String generateNow(String token){
        return generate(token, System.currentTimeMillis()/1000L + clockSkewSeconds);
    }
}
