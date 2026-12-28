// 自有桌面图标的离线生成器，坐标取自 studio/mark.svg。
// 编译示例（在 src 目录内的 PowerShell 执行）
// New-Item -ItemType Directory -Path ..\lab -Force | Out-Null
// & "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /optimize+ /codepage:65001 /r:System.Drawing.dll /out:..\lab\folio-icon.exe BrandIcon.cs
// & ..\lab\folio-icon.exe ..\lab\folio-icon.ico ..\lab\folio-icon.png
// 输出不依赖网络、外部贴图或字体。可选预览的像素标注只使用本机字体。

using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;

internal static class BrandIcon {
    private static readonly int[] Sizes = {16, 20, 24, 32, 40, 48, 64, 96, 128, 256};

    private static double Unit(double x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
    private static double Blend(double a, double b, double t) { return a + (b - a) * Unit(t); }
    private static double Square(double x) { return x * x; }
    private static double Spot(double x, double y) { return Math.Exp(-x*x-y*y); }
    private static int Channel(double v) { return (int)Math.Round(255 * Unit(v / 255)); }

    // 重复输出使用相同的纸纤维和磨砂纹路。
    private static double Grain(int x, int y) {
        unchecked {
            uint n = (uint)x * 3182382937u + (uint)y * 2664458231u;
            n ^= n >> 16;
            n *= 2146121005u;
            n ^= n >> 15;
            n *= 2221713035u;
            n ^= n >> 16;
            return (n & 65535) / 32767.5 - 1;
        }
    }

    private struct ColorF {
        public double R, G, B, A;
        public ColorF(double r, double g, double b, double a = 1) { R=r; G=g; B=b; A=a; }
        public ColorF Mix(ColorF to, double ratio) {
            return new ColorF(Blend(R,to.R,ratio), Blend(G,to.G,ratio), Blend(B,to.B,ratio), A);
        }
    }

    private struct Side {
        private readonly double x, y, dx, dy, length;
        public Side(double ax, double ay, double bx, double by) {
            x=ax; y=ay;
            length=Math.Sqrt(Square(bx-ax)+Square(by-ay));
            dx=(bx-ax)/length; dy=(by-ay)/length;
        }
        public double Line(double u, double v) { return dx*(v-y)-dy*(u-x); }
        public double Distance2(double u, double v) {
            double s=Math.Max(0,Math.Min(length,(u-x)*dx+(v-y)*dy));
            return Square(u-x-s*dx)+Square(v-y-s*dy);
        }
    }

    // 半平面内按重心坐标着色。外部用三条有限线段的精确距离还原圆角描边。
    private struct Face {
        private readonly Side ab, bc, ca;
        private readonly double altA, altB, altC;
        public Face(double ax,double ay,double bx,double by,double cx,double cy) {
            ab=new Side(ax,ay,bx,by); bc=new Side(bx,by,cx,cy); ca=new Side(cx,cy,ax,ay);
            altA=bc.Line(ax,ay); altB=ca.Line(bx,by); altC=ab.Line(cx,cy);
        }
        public double Depth(double x,double y) {
            double d=Math.Min(ab.Line(x,y),Math.Min(bc.Line(x,y),ca.Line(x,y)));
            if(d>=0) return d;
            return -Math.Sqrt(Math.Min(ab.Distance2(x,y),Math.Min(bc.Distance2(x,y),ca.Distance2(x,y))));
        }
        public ColorF Silver(int face,double x,double y,double depth,double small,double grain) {
            double a=Unit(bc.Line(x,y)/altA);
            double b=Unit(ca.Line(x,y)/altB);
            double c=Unit(ab.Line(x,y)/altC);
            double light, blue;
            if(face==0) {
                // 远翼上沿接天光，折痕一侧略暗。
                light = 218 + 28*a + 18*b - 61*c + 28*Spot((b-.59)/.18, .65*c);
                light += (a > 1.32*c ? 6 : -5) * Unit(1.8-2*b);
                blue = 11 + 18*c;
            } else if(face==1) {
                // 近翼的大面反光和外缘窄倒角分别计算。
                light = 225 + 20*a + 14*b - 51*c + 25*Spot((c-.16)/.18,b*.66);
                light -= 22 * Unit((.11*c-a)*57);
                light += 8 * Spot((b-.56)/.14,c*1.2);
                blue = 7 + 23*c;
            } else {
                light = 161 + 45*c + 42*a - 12*b;
                blue = 25;
            }
            light = Blend(light,face==2?223:252,small*.9);
            blue *= 1-small*.7;
            light += grain * (1-small);
            var metal = new ColorF(light-blue*.45,light+blue*.13,light+blue);
            double edge=Unit(1-depth/.78)*(1-small);
            double facing=ab.Line(x,y)<Math.Min(bc.Line(x,y),ca.Line(x,y))?1:.3;
            var polish = new ColorF(166,186,210).Mix(new ColorF(255,255,255),facing+.2*b);
            return metal.Mix(polish,edge*.93);
        }
    }

    // 圆角由连续超椭圆构造，细小图标使用额外留白补偿。
    private static double Panel(double x,double y,double half) {
        const double radius=14.8;
        double u=Math.Abs(x)-half+radius, v=Math.Abs(y)-half+radius;
        if(u<=0 || v<=0) return radius-Math.Max(u,v);
        const double p=2.48;
        return radius-Math.Pow(Math.Pow(u,p)+Math.Pow(v,p),1/p);
    }

    private sealed class Design {
        private readonly double small, scale, half, stroke, centerY;
        private readonly Face[] planes;
        public Design(int size) {
            small=Unit((40.0-size)/24);
            scale=Blend(.781,.84,small);
            half=Blend(29.4,31.8,small);
            centerY=Blend(30.95,31.87,small);
            stroke=Blend(.9,.77,small);
            // 只在任务栏小尺寸增大两翼间隙，保持三块剪影彼此独立可见。
            double k=small*small;
            planes = new Face[] {
                new Face(3,26.4-.52*k,59.1-.75*k,6.3-.59*k,22.3-.55*k,34.3-.59*k),
                new Face(28.7+.7*k,38.6+.25*k,60.4+.3*k,9.9+.61*k,42.6+.4*k,56.4),
                new Face(24.8-1.5*k,41.1,31.3-.62*k,49.3,24.3-1.65*k,55.9+.36*k)
            };
        }

        public ColorF Sample(double x,double y,double grain) {
            double border=Panel(x-32,y-centerY,half);
            if(border<0) {
                double shadow=Panel(x-32,y-centerY-1.22,half);
                double blur=Unit(1+shadow/1.86);
                return new ColorF(1,4,9,.26*blur*blur*(1-small));
            }
            double shine=Spot((x-10)/36,(y+6)/30);
            double reflected=Spot((x-52)/23,(y-67)/18);
            double fog=Spot((x-47)/20,(y-16)/14);
            double baseColor=16+33*shine+9*reflected+5*fog+grain*.52;
            double edge=Unit(1-border/.57);
            double inner=Unit(1-Math.Abs(border-.67)/.71);
            double height=Unit((42-y)/40);
            baseColor += (edge*(49+37*height)+inner*(7+20*height-6*reflected))*(1-small*.58);
            baseColor -= 6 * (1-small) * Spot(0,(border-1.32)/1.02);
            var graphite=new ColorF(Blend(baseColor,18,.11*small),
                                     baseColor+1.8+fog,baseColor+6+fog*3);
            double u=(x-32)/scale+31.72;
            double v=(y-centerY)/scale+31.6;
            double distance=100;
            for(int i=0;i<planes.Length;i++) {
                double d=planes[i].Depth(u,v)+stroke;
                if(d>=0) return planes[i].Silver(i,u,v,d,small,grain);
                distance=Math.Min(distance,-planes[i].Depth(u-.15,v-1.6)-stroke);
            }
            double penumbra=.31*Spot(0,Math.Max(0,distance)/3.4)+.23*Spot(0,Math.Max(0,distance)/.93);
            return graphite.Mix(new ColorF(0,2,6),penumbra);
        }
    }

    private static Bitmap Render(int size) {
        var model=new Design(size);
        int n=size<=32?12:size<=64?8:size<=128?6:4;
        double step=64.0/size/n;
        var bitmap=new Bitmap(size,size,PixelFormat.Format32bppArgb);
        for(int j=0;j<size;j++) for(int i=0;i<size;i++) {
            double r=0, g=0, b=0, alpha=0;
            double grain=(Grain(i,j)*1.52+Grain(i/4,j)*.77)*Unit((size-44.0)/84);
            for(int v=0;v<n;v++) for(int u=0;u<n;u++) {
                var color=model.Sample((i*n+u+.5)*step,(j*n+v+.5)*step,grain);
                alpha+=color.A;
                r+=color.A*Math.Min(255,color.R);
                g+=color.A*Math.Min(255,color.G);
                b+=color.A*Math.Min(255,color.B);
            }
            int opacity=Channel(255*alpha/(n*n));
            if(opacity>=3) bitmap.SetPixel(i,j,Color.FromArgb(opacity,
                                        Channel(r/alpha),Channel(g/alpha),Channel(b/alpha)));
        }
        return bitmap;
    }

    private static void WriteIcon(string path,Bitmap[] icons) {
        var blocks = new byte[icons.Length][];
        for(int i=0;i<icons.Length;i++) using(var stream=new MemoryStream()) {
            icons[i].Save(stream,ImageFormat.Png);
            blocks[i]=stream.ToArray();
        }
        using(var w=new BinaryWriter(File.Create(path))) {
            w.Write((ushort)0); w.Write((ushort)1); w.Write((ushort)icons.Length);
            int offset=6+16*icons.Length;
            for(int i=0;i<icons.Length;i++) {
                byte size=icons[i].Width==256?(byte)0:(byte)icons[i].Width;
                w.Write(size); w.Write(size); w.Write((ushort)0);
                w.Write((ushort)1); w.Write((ushort)32);
                w.Write(blocks[i].Length); w.Write(offset);
                offset += blocks[i].Length;
            }
            foreach(byte[] block in blocks) w.Write(block);
        }
    }

    private static void Preview(string path,Bitmap[] icons) {
        // 所有尺寸按实际像素绘制，便于检查桌面和通知栏上的识别度。
        using(var canvas=new Bitmap(980,560))
        using(var g=Graphics.FromImage(canvas))
        using(var font=new Font("Segoe UI",13,FontStyle.Regular,GraphicsUnit.Pixel))
        using(var labels=new SolidBrush(Color.FromArgb(101,106,115)))
        using(var dark=new SolidBrush(Color.FromArgb(28,29,32)))
        using(var format=new StringFormat { Alignment=StringAlignment.Center }) {
            g.Clear(Color.FromArgb(247,248,250));
            g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            g.FillRectangle(dark,0,350,980,210);
            for(int i=icons.Length-1,x=170;i>=6;i--) {
                int n=icons[i].Width;
                g.DrawImageUnscaled(icons[i],x-n/2,154-n/2);
                g.DrawString(n+" px",font,labels,x,302,format);
                x += (i==9?295:i==8?227:190);
            }
            int[] centers={59,138,221,310,405,507,618,743,890};
            for(int i=0;i<icons.Length-1;i++) {
                int n=icons[i].Width,x=centers[i];
                g.DrawImageUnscaled(icons[i],x-n/2,443-n/2);
                g.DrawString(n+" px",font,Brushes.Silver,x,522,format);
            }
            canvas.Save(path,ImageFormat.Png);
        }
    }

    public static int Main(string[] args) {
        if((args.Length!=1 && args.Length!=2) ||
            !Path.GetExtension(args[0]).Equals(".ico",StringComparison.OrdinalIgnoreCase) ||
            (args.Length==2 && !Path.GetExtension(args[1]).Equals(".png",StringComparison.OrdinalIgnoreCase))) {
            Console.Error.WriteLine("BrandIcon.exe output.ico [preview.png]");
            return 2;
        }
        var icons=Array.ConvertAll(Sizes,Render);
        try {
            WriteIcon(args[0],icons);
            if(args.Length==2) Preview(args[1],icons);
        }
        finally { foreach(var icon in icons) icon.Dispose(); }
        return 0;
    }
}
