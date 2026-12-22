using System;
using System.Globalization;

namespace UmaBoot {
    static class Ui {
        // Use the display language. Number and date formats can be different.
        internal static bool Simplified(string name) {
            var parts = (name ?? "").ToLowerInvariant().Replace('_','-').Split('-');
            if (parts.Length < 2 || parts[0] != "zh") return false;
            return parts[1] == "hans" || parts[1] == "chs" || parts[1] == "cn" || parts[1] == "sg";
        }

        internal static bool Chinese {
            get { return Simplified(CultureInfo.CurrentUICulture.Name); }
        }

        internal static string Text(string english, string chinese) {
            return Chinese ? chinese : english;
        }
    }
}
