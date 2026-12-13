using System;
using System.Reflection;

namespace AE360PrintClient;

/// <summary>Lectura de versión y metadatos del ensamblado (fecha de compilación vía InformationalVersion).</summary>
static class InformacionVersionCliente
{
    static readonly Lazy<string> LineaVersión = new(ObtenerTextoInterno);

    public static string LineaCorta => LineaVersión.Value;

    static string ObtenerTextoInterno()
    {
        var ensamblado = typeof(InformacionVersionCliente).Assembly;
        var info = ensamblado.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(info))
            return info.Trim();
        var v = ensamblado.GetName().Version;
        return v != null ? $"{v.Major}.{v.Minor}.{v.Build}" : "?";
    }
}
