Add-Type @'
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class Moldura {
  public struct P { public int X, Y; } public struct R { public int L, T, D, B; }
  public delegate bool CB(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] static extern bool GetCursorPos(out P p);
  [DllImport("user32.dll")] static extern bool EnumWindows(CB f, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int a, out int v, int n);
  public static List<string> Ver() {
    var o = new List<string>(); P p; SetProcessDPIAware(); GetCursorPos(out p);
    EnumWindows((h, l) => {
      R r; uint pid; int c = 0; GetWindowRect(h, out r); DwmGetWindowAttribute(h, 14, out c, 4);
      if (!IsWindowVisible(h) || c != 0 || p.X < r.L - 9 || p.X > r.D + 9 || p.Y < r.T - 9 || p.Y > r.B + 9) return true;
      var s = new StringBuilder(99); GetClassName(h, s, 99); GetWindowThreadProcessId(h, out pid);
      o.Add(System.Diagnostics.Process.GetProcessById((int)pid).ProcessName + " | " + s + " | " + (r.D - r.L) + "x" + (r.B - r.T));
      return true; }, IntPtr.Zero);
    return o;
  }
}
'@
Write-Host "Mouse em cima da moldura: 5 segundos..."; Start-Sleep 5; [Moldura]::Ver()
