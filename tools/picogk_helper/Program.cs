// PicoGK build helper for madphy.geometry.picogk_backend (ADR-0003). Builds a job headless and exports STL.
// Usage: KernelEval <job.json> <out_dir> <voxel_size_mm> [smoke|nostl]
// Jobs: {"mode": "parts"} from madphy.geometry.parts.parts_job() (union of revolved profiles,
// minus its "cuts": revolved rings, channel arrays and holes),
// otherwise the benchmark section from madphy.geometry.benchmark.job().

using System.Diagnostics;
using System.Numerics;
using System.Text.Json;
using PicoGK;

static class Prog
{
    static int Main(string[] args)
    {
        var metrics = new Dictionary<string, object?> { ["kernel"] = "picogk" };
        string outDir = args.Length > 1 ? args[1] : ".";
        Directory.CreateDirectory(outDir);
        try
        {
            float voxel = float.Parse(args[2], System.Globalization.CultureInfo.InvariantCulture);
            metrics["voxel_size"] = voxel;
            metrics["picogk_version"] = typeof(Library).Assembly.GetName().Version?.ToString();
            using var lib = new Library(voxel);
            if (args.Length > 3 && args[3] == "smoke")
            {
                using Voxels sph = Voxels.voxSphere(lib, Vector3.Zero, 10f);
                using Mesh m = new(sph);
                m.SaveToStlFile(Path.Combine(outDir, "sphere.stl"));
                sph.CalculateProperties(out float v, out BBox3 _);
                metrics["sphere_volume"] = v;
                metrics["ok"] = true;
                return Finish(metrics, outDir);
            }
            var job = JsonDocument.Parse(File.ReadAllText(args[0])).RootElement;
            bool noStl = args.Length > 3 && args[3] == "nostl";
            if (job.TryGetProperty("mode", out var mode) && mode.GetString() == "parts")
            {
                var swp = Stopwatch.StartNew();
                Voxels? all = null;
                int n = 0;
                foreach (var pj in job.GetProperty("parts").EnumerateArray())
                {
                    var part = new Profile(pj);
                    Stage($"part {part.Name}");
                    float pp = 2f * voxel + 1f;
                    var box = new BBox3(new Vector3(part.XMin - pp, -part.RMax - pp, -part.RMax - pp),
                                        new Vector3(part.XMax + pp, part.RMax + pp, part.RMax + pp));
                    Voxels v = new(lib, new PartImplicit(part), box);
                    if (all is null) all = v; else { all.BoolAdd(v); v.Dispose(); }
                    n++;
                }
                metrics["n_parts"] = n;
                int nc = 0;
                if (job.TryGetProperty("cuts", out var cuts))
                {
                    foreach (var cj in cuts.EnumerateArray())
                    {
                        string kind = cj.GetProperty("kind").GetString() ?? "";
                        Stage($"cut {cj.GetProperty("name").GetString()} ({kind})");
                        (IImplicit imp, BBox3 cbox) = CutImplicit(cj, 2f * voxel + 1f);
                        using Voxels cv = new(lib, imp, cbox);
                        all?.BoolSubtract(cv);
                        nc++;
                    }
                }
                metrics["n_cuts"] = nc;
                metrics["build_s"] = swp.Elapsed.TotalSeconds;
                metrics["voxels_mem_mb"] = lib.nVoxelsMemUsage() / 1048576.0;
                Export(all ?? throw new InvalidDataException("no parts in job"), metrics, outDir, noStl);
                metrics["ok"] = true;
                return Finish(metrics, outDir);
            }
            var g = new Section(job);
            metrics["variant"] = job.GetProperty("variant").GetString();

            var sw = Stopwatch.StartNew();
            float pad = 2f * voxel + 1f;
            var bodyBox = new BBox3(new Vector3(g.XMin - pad, -g.RMax - pad, -g.RMax - pad),
                                    new Vector3(g.XMax + pad, g.RMax + pad, g.RMax + pad));
            // Explicit Dispose (not `using`) frees each voxel field as soon as it is no longer needed.
            Stage("body");
            Voxels body = new(lib, new BandImplicit(g), bodyBox);
            metrics["body_s"] = sw.Elapsed.TotalSeconds;

            sw.Restart();
            Stage("cavity");
            float rc = g.RCavityMax + pad;
            var cavBox = new BBox3(new Vector3(g.XChStart - pad, -rc, -rc),
                                   new Vector3(g.XMan1 + pad, rc, rc));
            Voxels cavity = new(lib, new CavityImplicit(g), cavBox);
            metrics["cavity_s"] = sw.Elapsed.TotalSeconds;

            sw.Restart();
            Stage("boolean");
            body.BoolSubtract(cavity);
            cavity.Dispose();
            metrics["boolean_s"] = sw.Elapsed.TotalSeconds;
            metrics["voxels_mem_mb"] = lib.nVoxelsMemUsage() / 1048576.0;

            Export(body, metrics, outDir, noStl);
            // CalculateProperties is not used: it re-meshes and re-voxelizes the whole part
            // (doubling peak memory) and fills enclosed voids, so its volume omits the cavity.
            // Volumes come from meshcheck.py instead.
            metrics["build_s"] = (double)metrics["body_s"]! + (double)metrics["cavity_s"]! + (double)metrics["boolean_s"]!;
            metrics["ok"] = true;
        }
        catch (Exception ex)
        {
            metrics["ok"] = false;
            metrics["error"] = $"{ex.GetType().Name}: {ex.Message}";
            metrics["traceback"] = ex.ToString();
        }
        return Finish(metrics, outDir);
    }

    // Signed-distance function and padded bounding box of one cut from parts_job().
    static (IImplicit, BBox3) CutImplicit(JsonElement cj, float pad)
    {
        switch (cj.GetProperty("kind").GetString())
        {
            case "revolved":
            {
                var p = new Profile(cj);
                return (new PartImplicit(p), new BBox3(new Vector3(p.XMin - pad, -p.RMax - pad, -p.RMax - pad),
                                                       new Vector3(p.XMax + pad, p.RMax + pad, p.RMax + pad)));
            }
            case "channels":
            {
                var p = new Profile(cj);
                var imp = new ChannelArrayImplicit(p, cj.GetProperty("count").GetInt32(),
                    cj.GetProperty("rib_width").GetSingle(), cj.GetProperty("theta0").GetSingle());
                return (imp, new BBox3(new Vector3(p.XMin - pad, -p.RMax - pad, -p.RMax - pad),
                                       new Vector3(p.XMax + pad, p.RMax + pad, p.RMax + pad)));
            }
            case "hole":
            {
                Vector3 V(string k) { var a = cj.GetProperty(k); return new Vector3(a[0].GetSingle(), a[1].GetSingle(), a[2].GetSingle()); }
                Vector3 a0 = V("start"), b0 = V("end");
                float rad = 0.5f * cj.GetProperty("diameter").GetSingle();
                var r = new Vector3(rad + pad);
                return (new HoleImplicit(a0, b0, rad), new BBox3(Vector3.Min(a0, b0) - r, Vector3.Max(a0, b0) + r));
            }
            default:
                throw new InvalidDataException($"unknown cut kind {cj.GetProperty("kind")}");
        }
    }

    // Mesh ``body`` (disposed here) and write part.stl unless noStl.
    static void Export(Voxels body, Dictionary<string, object?> metrics, string outDir, bool noStl)
    {
        var sw = Stopwatch.StartNew();
        Stage("mesh");
        using Mesh msh = new(body);
        body.Dispose();
        metrics["mesh_s"] = sw.Elapsed.TotalSeconds;
        metrics["n_triangles"] = msh.nTriangleCount();
        // Binary STL size is exact: 80-byte header + 4-byte count + 50 bytes per triangle.
        metrics["stl_bytes_predicted"] = 84L + 50L * msh.nTriangleCount();
        if (noStl) return;
        sw.Restart();
        Stage("stl");
        string stl = Path.Combine(outDir, "part.stl");
        msh.SaveToStlFile(stl);
        metrics["stl_export_s"] = sw.Elapsed.TotalSeconds;
        metrics["stl_path"] = stl;
        metrics["stl_bytes"] = new FileInfo(stl).Length;
    }

    // Progress marker on stderr, so a native out-of-memory crash still shows the last stage.
    static void Stage(string name) => Console.Error.WriteLine($"stage: {name} (working set {Environment.WorkingSet / 1048576} MB)");

    static int Finish(Dictionary<string, object?> m, string outDir)
    {
        m["peak_mem_mb"] = Process.GetCurrentProcess().PeakWorkingSet64 / 1048576.0;
        string json = JsonSerializer.Serialize(m, new JsonSerializerOptions { WriteIndented = true });
        File.WriteAllText(Path.Combine(outDir, "metrics.json"), json);
        Console.WriteLine(JsonSerializer.Serialize(m));
        return m.TryGetValue("ok", out var ok) && ok is true ? 0 : 1;
    }
}

/// Shared tables resampled onto a uniform x grid for O(1) linear interpolation.
sealed class Section
{
    public readonly float XMin, XMax, XChStart, XChEnd, XMan0, XMan1, RMax, RCavityMax;
    public readonly int Count;
    readonly float x0, dx;
    readonly float[] rw, r1, r2, rout, phi, thc, cosA;

    public Section(JsonElement job)
    {
        Count = job.GetProperty("count").GetInt32();
        XMin = job.GetProperty("x_min").GetSingle();
        XMax = job.GetProperty("x_max").GetSingle();
        XChStart = job.GetProperty("x_channel_start").GetSingle();
        XChEnd = job.GetProperty("x_channel_end").GetSingle();
        XMan0 = job.GetProperty("x_manifold")[0].GetSingle();
        XMan1 = job.GetProperty("x_manifold")[1].GetSingle();
        var t = job.GetProperty("tables");
        double[] Arr(string k) => t.GetProperty(k).EnumerateArray().Select(e => e.GetDouble()).ToArray();
        double[] xs = Arr("x");
        const int N = 20001;
        x0 = XMin; dx = (XMax - XMin) / (N - 1);
        float[] Res(double[] v)
        {
            var o = new float[N]; int j = 0;
            for (int i = 0; i < N; i++)
            {
                double x = XMin + i * (double)dx;
                while (j < xs.Length - 2 && xs[j + 1] < x) j++;
                double f = Math.Clamp((x - xs[j]) / (xs[j + 1] - xs[j]), 0, 1);
                o[i] = (float)(v[j] + f * (v[j + 1] - v[j]));
            }
            return o;
        }
        rw = Res(Arr("r_w")); r1 = Res(Arr("r1")); r2 = Res(Arr("r2")); rout = Res(Arr("r_out"));
        phi = Res(Arr("phi")); thc = Res(Arr("theta_c"));
        cosA = new float[N];
        for (int i = 0; i < N; i++)
        {
            int a = Math.Max(i - 1, 0), b = Math.Min(i + 1, N - 1);
            float slope = (rw[b] - rw[a]) / ((b - a) * dx);
            cosA[i] = 1f / MathF.Sqrt(1f + slope * slope);  // radial -> normal distance
        }
        RMax = rout.Max();
        RCavityMax = r2.Max();
    }

    (int, float) Idx(float x)
    {
        // float32 cannot represent N - 1.0001 near N = 20001, so clamp the integer index.
        float u = Math.Clamp((x - x0) / dx, 0f, rw.Length - 1f);
        int i = Math.Min((int)u, rw.Length - 2);
        return (i, Math.Clamp(u - i, 0f, 1f));
    }

    static float L(float[] a, (int i, float f) k) => a[k.i] + k.f * (a[k.i + 1] - a[k.i]);

    public void At(float x, out float Rw, out float R1, out float R2, out float Rout, out float Phi, out float Thc, out float CosA)
    {
        var k = Idx(x);
        Rw = L(rw, k); R1 = L(r1, k); R2 = L(r2, k); Rout = L(rout, k);
        Phi = L(phi, k); Thc = L(thc, k); CosA = L(cosA, k);
    }
}

/// Solid band between r_w(x) and r_out(x) over [x_min, x_max] (approximate signed distance).
sealed class BandImplicit(Section g) : IImplicit
{
    public float fSignedDistance(in Vector3 p)
    {
        float r = MathF.Sqrt(p.Y * p.Y + p.Z * p.Z);
        g.At(p.X, out float rw, out _, out _, out float rout, out _, out _, out float c);
        float dr = MathF.Max(rw - r, r - rout) * c;
        float dx = MathF.Max(g.XMin - p.X, p.X - g.XMax);
        return MathF.Max(dr, dx);
    }
}

/// Union of N annular-sector channels and the exit manifold ring (approximate signed distance).
sealed class CavityImplicit(Section g) : IImplicit
{
    public float fSignedDistance(in Vector3 p)
    {
        float r = MathF.Sqrt(p.Y * p.Y + p.Z * p.Z);
        g.At(p.X, out _, out float r1, out float r2, out _, out float phi, out float thc, out float c);
        float dr = MathF.Max(r1 - r, r - r2) * c;
        float pitch = 2f * MathF.PI / g.Count;
        float u = MathF.Atan2(p.Z, p.Y) - thc;
        u -= pitch * MathF.Round(u / pitch);
        float dang = (MathF.Abs(u) - 0.5f * phi) * r;
        float dxc = MathF.Max(g.XChStart - p.X, p.X - g.XChEnd);
        float channels = MathF.Max(dr, MathF.Max(dang, dxc));
        float dxm = MathF.Max(g.XMan0 - p.X, p.X - g.XMan1);
        float ring = MathF.Max(dr, dxm);
        return MathF.Min(channels, ring);
    }
}

/// One revolved profile r_in(x) <= r_out(x), resampled onto a uniform x grid (see Section).
sealed class Profile
{
    public readonly string Name;
    public readonly float XMin, XMax, RMax;
    readonly float x0, dx;
    readonly float[] rin, rout, cIn, cOut;
    const int N = 20001;

    public Profile(JsonElement p)
    {
        Name = p.GetProperty("name").GetString() ?? "part";
        double[] Arr(string k) => p.GetProperty(k).EnumerateArray().Select(e => e.GetDouble()).ToArray();
        double[] xs = Arr("x");
        XMin = (float)xs[0]; XMax = (float)xs[^1];
        x0 = XMin; dx = (XMax - XMin) / (N - 1);
        float[] Res(double[] v)
        {
            var o = new float[N]; int j = 0;
            for (int i = 0; i < N; i++)
            {
                double x = XMin + i * (double)dx;
                while (j < xs.Length - 2 && xs[j + 1] < x) j++;
                double f = Math.Clamp((x - xs[j]) / (xs[j + 1] - xs[j]), 0, 1);
                o[i] = (float)(v[j] + f * (v[j + 1] - v[j]));
            }
            return o;
        }
        float[] Cos(float[] r)
        {
            var c = new float[N];
            for (int i = 0; i < N; i++)
            {
                int a = Math.Max(i - 1, 0), b = Math.Min(i + 1, N - 1);
                float slope = (r[b] - r[a]) / ((b - a) * dx);
                c[i] = 1f / MathF.Sqrt(1f + slope * slope);  // radial -> normal distance
            }
            return c;
        }
        rin = Res(Arr("r_in")); rout = Res(Arr("r_out"));
        cIn = Cos(rin); cOut = Cos(rout);
        RMax = rout.Max();
    }

    public void At(float x, out float Rin, out float Rout, out float CIn, out float COut)
    {
        float u = Math.Clamp((x - x0) / dx, 0f, N - 1f);
        int i = Math.Min((int)u, N - 2);
        float f = Math.Clamp(u - i, 0f, 1f);
        static float L(float[] a, int i, float f) => a[i] + f * (a[i + 1] - a[i]);
        Rin = L(rin, i, f); Rout = L(rout, i, f); CIn = L(cIn, i, f); COut = L(cOut, i, f);
    }
}

/// Solid between r_in(x) and r_out(x) over [x_min, x_max] (approximate signed distance).
sealed class PartImplicit(Profile g) : IImplicit
{
    public float fSignedDistance(in Vector3 p)
    {
        float r = MathF.Sqrt(p.Y * p.Y + p.Z * p.Z);
        g.At(p.X, out float rin, out float rout, out float cin, out float cout);
        float dr = MathF.Max((rin - r) * cin, (r - rout) * cout);
        float dx = MathF.Max(g.XMin - p.X, p.X - g.XMax);
        return MathF.Max(dr, dx);
    }
}

/// N annular-sector channels between r_in(x) and r_out(x) (madphy.geometry.parts.ChannelArray):
/// angular width phi(x) = 2 pi / N - rib / r_in(x), the first centred at theta0
/// (approximate signed distance).
sealed class ChannelArrayImplicit(Profile g, int count, float rib, float theta0) : IImplicit
{
    public float fSignedDistance(in Vector3 p)
    {
        float r = MathF.Sqrt(p.Y * p.Y + p.Z * p.Z);
        g.At(p.X, out float rin, out float rout, out float cin, out float cout);
        float dr = MathF.Max((rin - r) * cin, (r - rout) * cout);
        float pitch = 2f * MathF.PI / count;
        float phi = pitch - rib / rin;
        float u = MathF.Atan2(p.Z, p.Y) - theta0;
        u -= pitch * MathF.Round(u / pitch);
        float dang = (MathF.Abs(u) - 0.5f * phi) * r;
        float dx = MathF.Max(g.XMin - p.X, p.X - g.XMax);
        return MathF.Max(dr, MathF.Max(dang, dx));
    }
}

/// Straight cylinder from a to b with radius rad (madphy.geometry.parts.Hole).
sealed class HoleImplicit(Vector3 a, Vector3 b, float rad) : IImplicit
{
    readonly Vector3 n = Vector3.Normalize(b - a);
    readonly float len = Vector3.Distance(a, b);

    public float fSignedDistance(in Vector3 p)
    {
        Vector3 d = p - a;
        float t = Vector3.Dot(d, n);
        float radial = (d - t * n).Length() - rad;
        float axial = MathF.Max(-t, t - len);
        return MathF.Max(radial, axial);
    }
}
