using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace UmaBoot {
    // Preserve WinForms keyboard navigation, roles, native drop-down lists and high contrast.
    static class Look {
        internal static bool Dark { get; set; }
        internal static Color Canvas { get { return Dark ? Color.FromArgb(38,41,47) : Color.FromArgb(248,250,253); } }
        internal static Color Ink { get { return Dark ? Color.FromArgb(244,246,251) : Color.FromArgb(26,39,63); } }
        internal static Color SurfaceColor { get { return Dark ? Color.FromArgb(55,59,67) : Color.White; } }
        internal static Color FocusColor { get { return Dark ? Color.FromArgb(156,195,255) : Accent; } }
        internal static Color Muted { get { return Dark ? Color.FromArgb(192,204,225) : Color.FromArgb(76,93,119); } }
        internal static Color Disabled { get { return Dark ? Color.FromArgb(45,48,56) : Color.FromArgb(231,235,242); } }
        internal static readonly Color Accent = Color.FromArgb(34, 86, 210);
        internal static Color Tint { get { return Dark ? Color.FromArgb(42,61,98) : Color.FromArgb(230,238,255); } }
        internal static Color Edge { get { return Dark ? Color.FromArgb(99,108,123) : Color.FromArgb(198,207,221); } }
        internal const TextFormatFlags Text = TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine |
            TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding;

        internal static void Surface(Graphics g, Rectangle bounds, int unit, Color fill, Color outline) {
            Rectangle r = Rectangle.Inflate(bounds, -unit, -unit);
            int d = Math.Max(6, bounds.Height / 3);
            if (r.Height < d || r.Width < d) return;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (var path = new GraphicsPath()) {
                path.AddArc(r.Left, r.Top, d, d, 180, 90);
                path.AddArc(r.Right-d, r.Top, d, d, 270, 90);
                path.AddArc(r.Right-d, r.Bottom-d, d, d, 0, 90);
                path.AddArc(r.Left, r.Bottom-d, d, d, 90, 90);
                path.CloseFigure();
                using (var brush = new SolidBrush(fill)) g.FillPath(brush, path);
                using (var pen = new Pen(outline, unit)) g.DrawPath(pen, path);
            }
        }

        internal static void PaintChoice(ButtonBase b, PaintEventArgs e, bool primary, bool selected) {
            var g = e.Graphics;
            int unit = Math.Max(1, b.Font.Height / 15);
            bool hover = b.ClientRectangle.Contains(b.PointToClient(Control.MousePosition)) && b.Enabled;
            var fill = !b.Enabled ? Disabled :
                primary ? (hover ? Color.FromArgb(23,70,181) : Accent) :
                (selected ? Tint : hover ? (Dark ? Color.FromArgb(66,72,84) : Color.FromArgb(244,247,252)) : SurfaceColor);
            var color = !b.Enabled ? SystemColors.GrayText : primary ? Color.White : selected ? FocusColor : Ink;
            Surface(g,b.ClientRectangle,unit,fill,primary ? fill : selected ? FocusColor : Edge);
            Rectangle r = Rectangle.Inflate(b.ClientRectangle, -unit, -unit);
            if (selected) {
                int w = Math.Max(4, b.Font.Height/4), x = r.Left+2*w, y = r.Top + r.Height/2;
                using (var pen = new Pen(color, Math.Max(1.6f, w/2f))) {
                    pen.LineJoin = LineJoin.Round;
                    g.DrawLines(pen,new [] { new Point(x,y), new Point(x+w,y+w), new Point(x+3*w,y-w) });
                }
                r.X += 5*w;
                r.Width -= 5*w;
            }
            TextRenderer.DrawText(g, b.Text, b.Font, r, color, Text | TextFormatFlags.HorizontalCenter);
            if (b.Focused) ControlPaint.DrawFocusRectangle(g,
                Rectangle.Inflate(b.ClientRectangle, -4*unit, -4*unit), color, fill);
        }
    }

    // Match the drive, display and power symbols beside the three GTK rows.
    sealed class FieldLabel : Label {
        readonly int kind;
        internal FieldLabel(int index,string text) {
            kind=index;
            Text=text;
            TextAlign=ContentAlignment.MiddleLeft;
            UseMnemonic=false;
        }
        protected override void OnPaint(PaintEventArgs e) {
            var g=e.Graphics;
            int size=Font.Height;
            var state=g.Save();
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.TranslateTransform(0,(Height-size)/2f);
            g.ScaleTransform(size/20f,size/20f);
            using (var p=new Pen(ForeColor,1.8f)) {
                p.StartCap=p.EndCap=LineCap.Round;
                p.LineJoin=LineJoin.Round;
                if (kind==0) {
                    g.DrawRectangle(p,3,2,14,16);
                    g.DrawEllipse(p,6,5,8,8);
                    g.DrawLine(p,6,15.5f,8,15.5f);
                } else if (kind==1) {
                    g.DrawRectangle(p,2,3,16,11);
                    g.DrawLine(p,10,14,10,17);
                    g.DrawLine(p,6,17,14,17);
                } else {
                    g.DrawArc(p,3,3,14,14,-58,296);
                    g.DrawLine(p,10,1,10,9);
                }
            }
            g.Restore(state);
            int start=size*3/2;
            TextRenderer.DrawText(g,Text,Font,new Rectangle(start,0,Math.Max(0,Width-start),Height),ForeColor,Look.Text);
        }
    }

    sealed class ActionButton : Button {
        readonly bool primary;
        internal ActionButton(bool primary) {
            this.primary = primary;
            FlatStyle = SystemInformation.HighContrast ? FlatStyle.System : FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            SetStyle(ControlStyles.OptimizedDoubleBuffer, true);
        }
        protected override void OnPaint(PaintEventArgs e) {
            if (SystemInformation.HighContrast) base.OnPaint(e);
            else Look.PaintChoice(this, e, primary, false);
        }
    }
    sealed class PowerChoice : RadioButton {
        internal PowerChoice() {
            Appearance = Appearance.Button;
            FlatStyle = SystemInformation.HighContrast ? FlatStyle.System : FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            TextAlign = ContentAlignment.MiddleCenter;
            SetStyle(ControlStyles.OptimizedDoubleBuffer, true);
        }
        protected override void OnPaint(PaintEventArgs e) {
            if (SystemInformation.HighContrast) base.OnPaint(e);
            else Look.PaintChoice(this, e, false, Checked);
        }
    }

    sealed class ChoiceList : ComboBox {
        internal Func<int, bool, string> Caption;
        internal Func<int, bool, string> TagText;
        internal ChoiceList() {
            DropDownStyle = ComboBoxStyle.DropDownList;
            DrawMode = DrawMode.OwnerDrawFixed;
            IntegralHeight = false;
            MaxDropDownItems = 8;
            if (!SystemInformation.HighContrast)
                SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint |
                    ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
        }
        protected override void OnSelectedIndexChanged(EventArgs e) {
            base.OnSelectedIndexChanged(e);
            Invalidate();
        }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); }
        protected override void OnDropDownClosed(EventArgs e) { base.OnDropDownClosed(e); Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            if (!GetStyle(ControlStyles.UserPaint)) { base.OnPaint(e); return; }
            var g = e.Graphics;
            int h = Font.Height, unit = Math.Max(1,h/16);
            var color = Enabled ? Look.Ink : SystemColors.GrayText;
            var fill = Enabled ? Look.SurfaceColor : Look.Disabled;
            g.Clear(Parent.BackColor);
            Look.Surface(g,ClientRectangle,unit,fill,Focused ? Look.FocusColor : Look.Edge);
            int x = Width-h, y = Height/2, w = Math.Max(4,h/4);
            using (var pen = new Pen(Focused ? Look.FocusColor : color, Math.Max(1.6f,h/10f))) {
                pen.LineJoin = LineJoin.Round;
                g.DrawLines(pen,new [] {new Point(x-w,y-w/2),new Point(x,y+w/2),new Point(x+w,y-w/2)});
            }
            DrawChoice(g,new Rectangle(h/2,0,Math.Max(1,Width-5*h/2),Height),SelectedIndex,true,color);
        }
        protected override void OnDrawItem(DrawItemEventArgs e) {
            bool dark = Look.Dark && (e.State & DrawItemState.Selected) == 0;
            if (dark) {
                using (var brush = new SolidBrush(Look.SurfaceColor)) e.Graphics.FillRectangle(brush,e.Bounds);
            } else e.DrawBackground();
            var r = e.Bounds;
            r.Inflate(-Math.Max(4,Font.Height/3),0);
            DrawChoice(e.Graphics,r,e.Index,(e.State & DrawItemState.ComboBoxEdit) != 0,
                Enabled ? (dark ? Look.Ink : e.ForeColor) : SystemColors.GrayText);
            e.DrawFocusRectangle();
        }
        void DrawChoice(Graphics g, Rectangle r, int index, bool closed, Color color) {
            int inset = Math.Max(4, Font.Height/3);
            bool valid = index >= 0 && index < Items.Count;
            string value = valid ? Caption(index,closed) : Ui.Text("Choose a boot entry", "请选择启动项");
            string tag = valid && TagText != null ? TagText(index,closed) : "";
            if (tag.Length != 0) {
                int width = TextRenderer.MeasureText(g,tag,Font,Size.Empty,Look.Text).Width;
                if (r.Width > width + inset*4) {
                    var sub = closed && Enabled && !SystemInformation.HighContrast ? Look.Muted : color;
                    TextRenderer.DrawText(g,tag,Font,r,sub,Look.Text | TextFormatFlags.Right);
                    r.Width -= width + 2*inset;
                }
            }
            TextRenderer.DrawText(g,value,Font,r,color,Look.Text | TextFormatFlags.EndEllipsis);
        }
    }
}
