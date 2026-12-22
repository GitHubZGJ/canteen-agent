// 原创图标。以独立分辨率绘制，避免任务栏小图标出现锯齿。
using System;
using System.IO;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Collections.Generic;

class Artwork
{
    static byte[] Render(int size)
    {
        using (var canvas = new Bitmap(size, size, PixelFormat.Format32bppArgb))
        using (var g = Graphics.FromImage(canvas))
        using (var bg = new SolidBrush(Color.FromArgb(23, 103, 83)))
        using (var leaf = new SolidBrush(Color.FromArgb(213, 235, 156)))
        using (var path = new GraphicsPath())
        using (var stream = new MemoryStream())
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.ScaleTransform(size / 64f, size / 64f);
            path.AddArc(1, 1, 28, 28, 180, 90);
            path.AddArc(35, 1, 28, 28, 270, 90);
            path.AddArc(35, 35, 28, 28, 0, 90);
            path.AddArc(1, 35, 28, 28, 90, 90);
            path.CloseFigure();
            g.FillPath(bg, path);
            path.Reset();
            path.AddBezier(12, 32, 14, 43, 21, 48, 32, 48);
            path.AddBezier(32, 48, 43, 48, 50, 43, 52, 32);
            path.CloseFigure();
            g.FillPath(Brushes.White, path);
            using (var p = new Pen(Color.White, 3.8f))
            {
                p.StartCap = p.EndCap = LineCap.Round;
                g.DrawLine(p, 25, 51, 39, 51);
            }
            path.Reset();
            path.AddBezier(31, 28, 31, 17, 37, 12, 47, 12);
            path.AddBezier(47, 12, 47, 22, 41, 28, 31, 28);
            g.FillPath(leaf, path);
            path.Reset();
            path.AddBezier(28, 28, 21, 28, 17, 24, 17, 17);
            path.AddBezier(17, 17, 24, 17, 28, 21, 28, 28);
            g.FillPath(Brushes.White, path);
            canvas.Save(stream, ImageFormat.Png);
            return stream.ToArray();
        }
    }

    static void Main(string[] args)
    {
        int[] sizes = { 16, 20, 24, 32, 40, 48, 64, 96, 128, 256 };
        var images = new List<byte[]>();
        using (var output = new BinaryWriter(File.Create(args[0])))
        {
            output.Write((ushort)0);
            output.Write((ushort)1);
            output.Write((ushort)sizes.Length);
            int offset = 6 + 16 * sizes.Length;
            foreach (int n in sizes)
            {
                byte[] image = Render(n);
                images.Add(image);
                output.Write((byte)n);
                output.Write((byte)n);
                output.Write((ushort)0);
                output.Write((ushort)1);
                output.Write((ushort)32);
                output.Write(image.Length);
                output.Write(offset);
                offset += image.Length;
            }
            foreach (byte[] image in images) output.Write(image);
        }
    }
}
