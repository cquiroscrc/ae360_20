using System;
using System.Collections;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Diagnostics;
using Microsoft.Win32;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Interactivity;
using Avalonia.Media;
using Avalonia.Layout;
using Avalonia.Platform;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace AE360PrintClient;

public partial class MainWindow : Window
{
    PrintClient? _client;
    CancellationTokenSource? _cts;
    List<PrinterItem> _currentPrinters = new();
    List<LogEntry> _allLogEntries = new();
    List<JobEntry> _jobHistory = new();
    /// <summary>Nombres de impresoras marcadas guardadas en disco. null = no hay clave (primera vez: todas).</summary>
    HashSet<string>? _preferenciaImpresoras;

    TrayIcon? _iconoBandeja;
    /// <summary>Si es true, la ventana puede cerrarse (salida explícita); si no, Cerrar minimiza a la bandeja.</summary>
    bool _cerrandoAplicacion;

    /// <summary>Evita escribir el registro al sincronizar la casilla desde disco al abrir la ventana.</summary>
    bool _omitirEventoInicioConWindows;

    bool _conexionEnProgreso;
    bool _intentoConexionInicialRealizado;

    public MainWindow()
    {
        InitializeComponent();
        var lineaVersion = InformacionVersionCliente.LineaCorta;
        Title = "AE360 Print Client";
        LblVersion.Text = lineaVersion;
        Log.Info($"Inicio del cliente. Versión: {lineaVersion}. Ejecutable: {Path.GetFileName(Environment.ProcessPath ?? "")}. Config: {ConfigManager.RutaArchivoConfig}");
        LoadConfig();
        if (RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            ChkInicioConWindows.IsCheckedChanged += ChkInicioConWindows_IsCheckedChanged;
        else
            ChkInicioConWindows.IsVisible = false;
        Opened += (_, __) => _ = IntentarConexionAutomaticaAlInicioAsync();
        Log.OnNewEntry += (level, line) =>
        {
            var match = Regex.Match(line, @"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) - (INFO|ERROR) - (.+)$");
            var entry = match.Success
                ? new LogEntry { Timestamp = match.Groups[1].Value, Level = match.Groups[2].Value, Message = match.Groups[3].Value }
                : new LogEntry { Message = line };
            Avalonia.Threading.Dispatcher.UIThread.Post(() =>
            {
                _allLogEntries.Add(entry);
                FilterAndDisplayLogs();
            });
        };

        InicializarIconoBandeja();
    }

    /// <summary>Si hay URL e impresoras marcadas, conecta sin pulsar Iniciar (útil con «Iniciar con Windows»).</summary>
    async Task IntentarConexionAutomaticaAlInicioAsync()
    {
        if (_intentoConexionInicialRealizado)
            return;
        _intentoConexionInicialRealizado = true;

        try
        {
            await Task.Delay(300);
            if (_client is { Running: true })
                return;
            if (string.IsNullOrWhiteSpace(TxtUrl.Text))
            {
                Log.Info("Conexión automática al inicio omitida: no hay URL de Odoo.");
                return;
            }

            if (GetSelectedPrinters().Count == 0)
            {
                Log.Info("Conexión automática al inicio omitida: no hay impresoras seleccionadas.");
                return;
            }

            await IniciarConexionOdooAsync(conDialogos: false);
        }
        catch (Exception ex)
        {
            Log.Error($"Conexión automática al inicio: {ex.Message}");
        }
    }

    void InicializarIconoBandeja()
    {
        try
        {
            var aplicacion = Application.Current;
            if (aplicacion == null)
                return;

            var contenedor = TrayIcon.GetIcons(aplicacion);
            if (contenedor == null)
            {
                contenedor = new TrayIcons();
                TrayIcon.SetIcons(aplicacion, contenedor);
            }

            _iconoBandeja = new TrayIcon
            {
                ToolTipText = "AE360 Print Client — clic para abrir",
            };

            try
            {
                if (Icon != null)
                    _iconoBandeja.Icon = Icon;
                else
                {
                    using var flujo = AssetLoader.Open(new Uri("avares://AE360PrintClient/Assets/icon.ico"));
                    _iconoBandeja.Icon = new WindowIcon(flujo);
                }
            }
            catch (Exception ex)
            {
                Log.Info($"Icono de bandeja: recurso no cargado ({ex.Message})");
            }

            var menu = new NativeMenu();
            var itemAbrir = new NativeMenuItem("Abrir / Restaurar");
            itemAbrir.Click += (_, __) => RestaurarVentanaDesdeBandeja();
            var itemSalir = new NativeMenuItem("Salir");
            itemSalir.Click += (_, __) => SalirDesdeBandeja();
            menu.Add(itemAbrir);
            menu.Add(new NativeMenuItemSeparator());
            menu.Add(itemSalir);
            _iconoBandeja.Menu = menu;
            _iconoBandeja.Clicked += (_, __) => RestaurarVentanaDesdeBandeja();

            contenedor.Add(_iconoBandeja);
            Log.Info("Bandeja del sistema: icono registrado (minimizar o cerrar oculta la ventana).");
        }
        catch (Exception ex)
        {
            Log.Error($"Bandeja del sistema no disponible: {ex.Message}");
        }
    }

    void RestaurarVentanaDesdeBandeja()
    {
        Avalonia.Threading.Dispatcher.UIThread.Post(() =>
        {
            ShowInTaskbar = true;
            Show();
            WindowState = WindowState.Normal;
            Activate();
        });
    }

    /// <summary>Quita el botón de la barra de tareas y oculta la ventana (solo bandeja).</summary>
    void OcultarVentanaSoloEnBandeja()
    {
        ShowInTaskbar = false;
        Hide();
        SetCurrentValue(WindowStateProperty, WindowState.Normal);
    }

    void SalirDesdeBandeja()
    {
        Avalonia.Threading.Dispatcher.UIThread.Post(() =>
        {
            _cerrandoAplicacion = true;
            StopConnection();
            _client = null;
            if (Application.Current?.ApplicationLifetime is IClassicDesktopStyleApplicationLifetime escritorio)
                escritorio.Shutdown();
        });
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == WindowStateProperty
            && change.GetNewValue<WindowState?>() == WindowState.Minimized)
        {
            OcultarVentanaSoloEnBandeja();
        }
    }

    protected override void OnClosing(WindowClosingEventArgs e)
    {
        if (_cerrandoAplicacion
            || e.CloseReason == WindowCloseReason.ApplicationShutdown
            || e.CloseReason == WindowCloseReason.OSShutdown)
        {
            base.OnClosing(e);
            return;
        }

        e.Cancel = true;
        OcultarVentanaSoloEnBandeja();
        base.OnClosing(e);
    }

    void LoadConfig()
    {
        var config = ConfigManager.Load();
        TxtUrl.Text = config.GetStr("odoo_url");
        TxtName.Text = config.GetStr("client_name");
        TxtLogin.Text = config.GetStr("odoo_login");
        if (config.TryGetValue("ws_port", out var port))
            NumPort.Value = Convert.ToDecimal(port);
        _preferenciaImpresoras = DictExtensions.CargarPreferenciaImpresoras(config);
        RefreshPrinters();
        SincronizarCasillaInicioConWindowsDesdeRegistro();
    }

    void SincronizarCasillaInicioConWindowsDesdeRegistro()
    {
        if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
        {
            ChkInicioConWindows.IsVisible = false;
            return;
        }

        ChkInicioConWindows.IsVisible = true;
        _omitirEventoInicioConWindows = true;
        try
        {
            ChkInicioConWindows.IsChecked = InicioAutomaticoWindows.EstaActivoParaEsteEjecutable();
        }
        finally
        {
            _omitirEventoInicioConWindows = false;
        }
    }

    async void ChkInicioConWindows_IsCheckedChanged(object? sender, RoutedEventArgs e)
    {
        if (_omitirEventoInicioConWindows)
            return;
        var deseado = ChkInicioConWindows.IsChecked == true;
        var (exito, mensajeError) = InicioAutomaticoWindows.EstablecerInicioAutomatico(deseado);
        if (exito)
        {
            Log.Info(deseado ? "Inicio con Windows activado (HKCU Run)." : "Inicio con Windows desactivado (HKCU Run).");
            return;
        }

        _omitirEventoInicioConWindows = true;
        try
        {
            ChkInicioConWindows.IsChecked = !deseado;
        }
        finally
        {
            _omitirEventoInicioConWindows = false;
        }

        await ShowError($"No se pudo cambiar el inicio automático con Windows.\n{mensajeError ?? "Error desconocido."}");
    }

    async void GuardarSeleccionImpresorasEnDisco()
    {
        try
        {
            var configuracion = ConfigManager.Load();
            configuracion["impresoras_seleccionadas"] = GetSelectedPrinters()
                .Select(p => p.Name.Trim())
                .Where(n => n.Length > 0)
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .ToList();
            ConfigManager.Save(configuracion);
            _preferenciaImpresoras = PreferenciaImpresorasDisc.ConjuntoDesdeNombres(GetSelectedPrinters().Select(p => p.Name));
        }
        catch { /* no bloquear la UI */ }

        await SincronizarSeleccionConOdooSiConectadoAsync();
    }

    /// <summary>Tras marcar impresoras, envía la lista a Odoo si el cliente está activo.</summary>
    async Task SincronizarSeleccionConOdooSiConectadoAsync()
    {
        var cliente = _client;
        if (cliente == null || !cliente.Running || !cliente.Connected || string.IsNullOrEmpty(cliente.ClientUuid))
            return;

        void EnUi(Action accion) => Avalonia.Threading.Dispatcher.UIThread.Post(accion);

        EnUi(() =>
        {
            if (_client != cliente || !cliente.Running) return;
            SetStatus($"Conectado: {cliente.ClientUuid} — Enviando selección de impresoras a Odoo…", Color.FromRgb(0, 120, 212));
        });

        var (exito, mensajeError, conteoOdoo, enviadas) = await cliente.PushPrintersToServerAsync();

        EnUi(() =>
        {
            if (_client != cliente || !cliente.Running) return;
            var uuid = cliente.ClientUuid ?? "";
            if (exito)
            {
                var detalle = (conteoOdoo.HasValue && conteoOdoo.Value != enviadas)
                    ? $"Odoo aceptó la lista ({enviadas} enviadas, confirmación servidor: {conteoOdoo.Value})."
                    : $"Odoo aceptó la lista de impresoras ({enviadas} ítem(s)).";
                SetStatus(
                    $"Conectado: {uuid} — {detalle} {DateTime.Now:HH:mm:ss}",
                    Color.FromRgb(0x10, 0x7C, 0x10));
                Log.Info($"Selección sincronizada con Odoo: {enviadas} impresora(s) en el envío.");
            }
            else
            {
                var detalle = string.IsNullOrWhiteSpace(mensajeError) ? "error desconocido" : mensajeError;
                SetStatus($"Conectado: {uuid} — No se pudo actualizar Odoo: {detalle}", Color.FromRgb(0xC4, 0x2B, 0x1C));
            }
        });
    }

    async void BtnStart_Click(object? sender, RoutedEventArgs e) =>
        await IniciarConexionOdooAsync(conDialogos: true);

    async Task IniciarConexionOdooAsync(bool conDialogos)
    {
        if (_conexionEnProgreso)
            return;
        if (_client is { Running: true })
            return;

        var odooUrl = TxtUrl.Text?.Trim() ?? "";
        var clientName = TxtName.Text?.Trim() ?? "";
        var odooLogin = TxtLogin.Text?.Trim() ?? "";
        var port = (int)(NumPort.Value ?? 8765);

        if (string.IsNullOrEmpty(odooUrl))
        {
            if (conDialogos)
                await ShowError("Debe ingresar la URL de Odoo");
            else
                Log.Info("Conexión automática omitida: falta la URL de Odoo.");
            return;
        }

        var selectedPrinters = GetSelectedPrinters();
        if (selectedPrinters.Count == 0)
        {
            if (conDialogos)
            {
                var res = await ShowQuestion("No hay impresoras seleccionadas. ¿Desea continuar sin impresoras?");
                if (!res) return;
            }
            else
            {
                Log.Info("Conexión automática omitida: no hay impresoras seleccionadas.");
                return;
            }
        }

        _conexionEnProgreso = true;
        try
        {
            var config = ConfigManager.Load();
            var savedUuid = config.GetStr("client_uuid");
            var savedToken = config.GetStr("saved_token");

            _client = new PrintClient(odooUrl, clientName, port, savedToken, odooLogin, selectedPrinters);
            _client.ObtenerImpresorasSeleccionadasActuales = () => GetSelectedPrinters();
            _client.OnJobProcessed += entry =>
            {
                Avalonia.Threading.Dispatcher.UIThread.Post(() =>
                {
                    _jobHistory.Insert(0, entry);
                    if (_jobHistory.Count > 200) _jobHistory.RemoveAt(_jobHistory.Count - 1);
                    LstJobs.ItemsSource = null;
                    LstJobs.ItemsSource = _jobHistory;
                });
            };
            if (!string.IsNullOrEmpty(savedUuid))
                _client.ClientUuid = savedUuid;

            if (!string.IsNullOrEmpty(savedUuid) && !string.IsNullOrEmpty(savedToken))
            {
                SetStatus("Verificando conexión...", Colors.Orange);
                var heartbeatOk = await _client.HeartbeatAsync();
                if (heartbeatOk)
                {
                    _client.Connected = true;
                    _client.Running = true;
                    SetStatus($"Reconectado: {savedUuid}", Colors.Green);
                    Log.Info($"Reconectado con UUID: {savedUuid}");
                    SaveConfig(odooUrl, clientName, odooLogin, port, savedUuid, savedToken);
                    StartPolling();
                    return;
                }

                Log.Info("Credenciales inválidas, re-registrando...");
            }

            SetStatus("Registrando en Odoo...", Colors.Orange);
            var (ok, errorMsg) = await _client.RegisterAsync();
            if (!ok)
            {
                SetStatus("Error al registrar", Colors.Red);
                if (conDialogos)
                    await ShowError($"No se pudo registrar en Odoo:\n{errorMsg}");
                else
                    Log.Error($"Conexión automática: registro en Odoo fallido. {errorMsg}");
                return;
            }

            _client.Connected = true;
            _client.Running = true;
            SetStatus($"Conectado: {_client.ClientUuid}", Colors.Green);
            SaveConfig(odooUrl, clientName, odooLogin, port, _client.ClientUuid ?? "", _client.AccessToken ?? "");

            if (_client.ServerPrinters.Count > 0)
            {
                _currentPrinters.Clear();
                foreach (var p in _client.ServerPrinters)
                {
                    var marcado = _preferenciaImpresoras != null && _preferenciaImpresoras.Contains(p.Name.Trim());
                    var elemento = new PrinterItem
                    {
                        Info = p,
                        IsSelected = marcado,
                        AlCambiarSeleccion = GuardarSeleccionImpresorasEnDisco
                    };
                    _currentPrinters.Add(elemento);
                }

                LstPrinters.ItemsSource = null;
                LstPrinters.ItemsSource = _currentPrinters;
            }

            StartPolling();
        }
        finally
        {
            _conexionEnProgreso = false;
        }
    }

    void SaveConfig(string odooUrl, string clientName, string odooLogin, int port, string uuid, string token)
    {
        var configuracion = ConfigManager.Load();
        configuracion["odoo_url"] = odooUrl;
        configuracion["client_name"] = clientName;
        configuracion["access_token"] = "";
        configuracion["odoo_login"] = odooLogin;
        configuracion["ws_port"] = port;
        configuracion["client_uuid"] = uuid;
        configuracion["saved_token"] = token;
        configuracion["impresoras_seleccionadas"] = GetSelectedPrinters()
            .Select(p => p.Name.Trim())
            .Where(n => n.Length > 0)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();
        ConfigManager.Save(configuracion);
        _preferenciaImpresoras = PreferenciaImpresorasDisc.ConjuntoDesdeNombres(GetSelectedPrinters().Select(p => p.Name));
    }

    void StartPolling()
    {
        _cts = new CancellationTokenSource();
        _client!.Running = true;

        // Polling de jobs y sincronización
        var pollingTask = Task.Run(async () =>
        {
            while (!_cts.Token.IsCancellationRequested && _client.Running)
            {
                try
                {
                    _ = await _client.PushPrintersToServerAsync();
                    await _client.PollJobsAsync();
                    await _client.SyncPrintersAsync();
                    await Task.Delay(TimeSpan.FromSeconds(5), _cts.Token);
                }
                catch (TaskCanceledException) { break; }
                catch (Exception ex)
                {
                    Log.Error($"Polling error: {ex.Message}");
                }
            }
        }, _cts.Token);

        // Heartbeat
        var heartbeatTask = Task.Run(async () =>
        {
            while (!_cts.Token.IsCancellationRequested && _client.Running)
            {
                try
                {
                    await _client.HeartbeatAsync();
                    await Task.Delay(TimeSpan.FromSeconds(30), _cts.Token);
                }
                catch (TaskCanceledException) { break; }
                catch (Exception ex)
                {
                    Log.Error($"Heartbeat error: {ex.Message}");
                }
            }
        }, _cts.Token);

        BtnStart.IsEnabled = false;
        BtnStop.IsEnabled = true;
        RefreshPrinters();
    }

    void StopConnection()
    {
        if (_client != null) _client.Running = false;
        _cts?.Cancel();
        SetStatus("Detenido", Colors.Gray);
        BtnStart.IsEnabled = true;
        BtnStop.IsEnabled = false;
        Log.Info("Conexión cerrada");
    }

    void BtnStop_Click(object? sender, RoutedEventArgs e)
    {
        StopConnection();
        _client = null;
    }

    void BtnRefresh_Click(object? sender, RoutedEventArgs e) => RefreshPrinters();

    async void BtnViewLog_Click(object? sender, RoutedEventArgs e)
    {
        await Task.CompletedTask;
        PestanaPrincipal.SelectedIndex = 1;
        RefreshLogEntries();
    }

    void BtnRefreshLog_Click(object? sender, RoutedEventArgs e) => RefreshLogEntries();
    void BtnClearLog_Click(object? sender, RoutedEventArgs e)
    {
        Log.Clear();
        _allLogEntries.Clear();
        LstLogEntries.ItemsSource = null;
        LblLogStatus.Text = "Log limpiado";
    }

    void RefreshLogEntries()
    {
        _allLogEntries = Log.ReadEntries();
        FilterAndDisplayLogs();
    }

    void FilterAndDisplayLogs()
    {
        var filtered = _allLogEntries.Where(e =>
            (ChkInfo.IsChecked == true && e.Level == "INFO") ||
            (ChkError.IsChecked == true && e.Level == "ERROR") ||
            (string.IsNullOrEmpty(e.Level) && ChkInfo.IsChecked == true)
        ).ToList();

        LstLogEntries.ItemsSource = filtered;
        LblLogStatus.Text = $"{filtered.Count} entradas (Total: {_allLogEntries.Count})";
    }

    void BtnClearJobs_Click(object? sender, RoutedEventArgs e)
    {
        _jobHistory.Clear();
        LstJobs.ItemsSource = null;
    }

    async void LstJobs_DoubleTapped(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (LstJobs.SelectedItem is not JobEntry trabajo) return;
        var tituloVentana = $"Job: {trabajo.JobTitle}";
        var cuerpo = $"UUID: {trabajo.JobUuid}\nImpresora: {trabajo.PrinterName}\nEstado: {trabajo.Status}\nHora: {trabajo.ProcessedAt:yyyy-MM-dd HH:mm:ss}";
        if (!string.IsNullOrEmpty(trabajo.Error))
            cuerpo += $"\n\nMensaje resumido:\n{trabajo.Error}";
        if (!string.IsNullOrEmpty(trabajo.TextoDiagnosticoCompleto))
            cuerpo += $"\n\n--- Diagnóstico técnico (excepción o traza interna) ---\n{trabajo.TextoDiagnosticoCompleto}";
        var tieneDiagnostico = !string.IsNullOrEmpty(trabajo.TextoDiagnosticoCompleto);
        var dlg = new Window
        {
            Title = tituloVentana,
            Width = 720,
            Height = tieneDiagnostico ? 520 : 360,
            MinHeight = 280,
            MinWidth = 480,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = new ScrollViewer
            {
                Content = new TextBox
                {
                    Text = cuerpo,
                    FontFamily = new Avalonia.Media.FontFamily("Consolas,Monospace"),
                    FontSize = 11,
                    TextWrapping = Avalonia.Media.TextWrapping.Wrap,
                    Margin = new Avalonia.Thickness(16),
                    IsReadOnly = true,
                    BorderThickness = new Avalonia.Thickness(0),
                    Background = Avalonia.Media.Brushes.Transparent,
                    Padding = new Avalonia.Thickness(0),
                    MinHeight = tieneDiagnostico ? 400 : 200
                }
            }
        };
        await dlg.ShowDialog(this);
    }

    List<PrinterInfo> GetSelectedPrinters()
    {
        return _currentPrinters.Where(p => p.IsSelected).Select(p => p.Info).ToList();
    }

    void RefreshPrinters()
    {
        _currentPrinters.Clear();

        var impresoras = _client?.GetPrinters() ?? PrintClient.GetAvailablePrinters();
        foreach (var p in impresoras)
        {
            var marcado = _preferenciaImpresoras != null && _preferenciaImpresoras.Contains(p.Name.Trim());
            _currentPrinters.Add(new PrinterItem
            {
                Info = p,
                IsSelected = marcado,
                AlCambiarSeleccion = GuardarSeleccionImpresorasEnDisco
            });
        }

        LstPrinters.ItemsSource = null;
        LstPrinters.ItemsSource = _currentPrinters;
        if (_currentPrinters.Count == 0)
        {
            LstPrinters.ItemsSource = new[]
            {
                new PrinterItem
                {
                    Info = new PrinterInfo { Name = "No se detectaron impresoras", Type = "" },
                    IsSelected = false
                }
            };
        }
    }

    void SetStatus(string text, Color color)
    {
        LblStatus.Text = text;
        LblStatus.Foreground = new SolidColorBrush(color);
    }

    Task ShowError(string mensaje)
    {
        var cajaTexto = new TextBox
        {
            Text = mensaje,
            IsReadOnly = true,
            TextWrapping = Avalonia.Media.TextWrapping.Wrap,
            AcceptsReturn = true,
            FontSize = 13,
            Margin = new Avalonia.Thickness(12),
            BorderThickness = new Avalonia.Thickness(0),
            Background = Avalonia.Media.Brushes.Transparent,
            MinHeight = 80
        };
        var dlg = new Window
        {
            Title = "Error",
            Width = 520,
            Height = Math.Min(420, 180 + mensaje.Length / 4),
            MinHeight = 200,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = new ScrollViewer
            {
                Content = cajaTexto,
                HorizontalScrollBarVisibility = Avalonia.Controls.Primitives.ScrollBarVisibility.Disabled
            }
        };
        return dlg.ShowDialog(this);
    }

    Task<bool> ShowQuestion(string msg)
    {
        var tcs = new TaskCompletionSource<bool>();
        var panel = new StackPanel { Orientation = Orientation.Vertical, Spacing = 10, Margin = new Avalonia.Thickness(20) };
        panel.Children.Add(new TextBlock { Text = msg, TextWrapping = Avalonia.Media.TextWrapping.Wrap });

        var btns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Center, Spacing = 10 };
        var btnYes = new Button { Content = "Sí", Width = 80 };
        var btnNo = new Button { Content = "No", Width = 80 };

        Window? dlg = null;
        dlg = new Window
        {
            Title = "Confirmar",
            Width = 350, Height = 180,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = panel
        };

        btnYes.Click += (s, e) => { tcs.SetResult(true); dlg.Close(); };
        btnNo.Click += (s, e) => { tcs.SetResult(false); dlg.Close(); };

        btns.Children.Add(btnYes);
        btns.Children.Add(btnNo);
        panel.Children.Add(btns);

        dlg.ShowDialog(this);
        return tcs.Task;
    }
}

/// <summary>Inicio con sesión de usuario: <c>HKCU\Software\Microsoft\Windows\CurrentVersion\Run</c>.</summary>
static class InicioAutomaticoWindows
{
    const string RutaSubclaveRun = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string NombreValor = "AE360PrintClient";

    /// <summary>True si la entrada Run apunta al mismo .exe que está en ejecución.</summary>
    public static bool EstaActivoParaEsteEjecutable()
    {
        if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            return false;
        try
        {
            using var clave = Registry.CurrentUser.OpenSubKey(RutaSubclaveRun, false);
            var bruto = clave?.GetValue(NombreValor) as string;
            return RutasCoinciden(bruto, Environment.ProcessPath);
        }
        catch
        {
            return false;
        }
    }

    /// <summary>Añade o quita la entrada en Run. No requiere elevación (HKCU).</summary>
    public static (bool exito, string? error) EstablecerInicioAutomatico(bool activar)
    {
        if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            return (false, "Solo está disponible en Windows.");

        try
        {
            using var clave = Registry.CurrentUser.OpenSubKey(RutaSubclaveRun, writable: true);
            if (clave == null)
                return (false, "No se pudo abrir la clave Run del usuario actual.");

            if (!activar)
            {
                try
                {
                    clave.DeleteValue(NombreValor, throwOnMissingValue: false);
                }
                catch (Exception ex)
                {
                    return (false, ex.Message);
                }

                return (true, null);
            }

            var rutaExe = Environment.ProcessPath;
            if (string.IsNullOrWhiteSpace(rutaExe))
                return (false, "No se obtuvo la ruta del ejecutable (ProcessPath vacío).");

            if (!File.Exists(rutaExe))
                return (false, $"El archivo no existe: {rutaExe}");

            var valor = "\"" + rutaExe + "\"";
            clave.SetValue(NombreValor, valor, RegistryValueKind.String);
            return (true, null);
        }
        catch (UnauthorizedAccessException ex)
        {
            return (false, $"Permiso denegado al escribir el registro: {ex.Message}");
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    static bool RutasCoinciden(string? valorRegistro, string? rutaProceso)
    {
        var a = NormalizarRuta(valorRegistro);
        var b = NormalizarRuta(rutaProceso);
        if (a == null || b == null)
            return false;
        return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
    }

    static string? NormalizarRuta(string? valor)
    {
        if (string.IsNullOrWhiteSpace(valor))
            return null;
        try
        {
            var texto = valor.Trim().Trim('"');
            return Path.GetFullPath(texto);
        }
        catch
        {
            return null;
        }
    }
}

class PrinterItem : INotifyPropertyChanged
{
    bool _estaSeleccionada;

    public PrinterInfo Info { get; set; } = new();

    public bool IsSelected
    {
        get => _estaSeleccionada;
        set
        {
            if (_estaSeleccionada == value) return;
            _estaSeleccionada = value;
            OnPropertyChanged();
            AlCambiarSeleccion?.Invoke();
        }
    }

    /// <summary>Invocado al marcar o desmarcar; persiste la lista en JSON.</summary>
    public Action? AlCambiarSeleccion { get; set; }

    public string DisplayName => $"{Info.Name} ({Info.Type})";

    public event PropertyChangedEventHandler? PropertyChanged;

    void OnPropertyChanged([CallerMemberName] string? nombrePropiedad = null)
        => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nombrePropiedad));
}

class PrinterInfo
{
    public string Name { get; set; } = "";
    public string Type { get; set; } = "windows";
}

class LogEntry
{
    public string Timestamp { get; set; } = "";
    public string Level { get; set; } = "";
    public string Message { get; set; } = "";
    public Avalonia.Media.IBrush LevelBrush => Level switch
    {
        "INFO" => new Avalonia.Media.SolidColorBrush(Avalonia.Media.Color.FromRgb(0x10, 0x7C, 0x10)),
        "ERROR" => new Avalonia.Media.SolidColorBrush(Avalonia.Media.Color.FromRgb(0xC4, 0x2B, 0x1C)),
        _ => new Avalonia.Media.SolidColorBrush(Avalonia.Media.Color.FromRgb(0x20, 0x1F, 0x1E))
    };
}

class JobEntry
{
    public string JobUuid { get; set; } = "";
    public string JobTitle { get; set; } = "";
    public string PrinterName { get; set; } = "";
    public string Status { get; set; } = "";
    public DateTime ProcessedAt { get; set; }
    public string Error { get; set; } = "";
    /// <summary>ToString() de la excepción (mensaje, inner, stack). Vacío si el fallo no fue por excepción.</summary>
    public string TextoDiagnosticoCompleto { get; set; } = "";
    public string ProcessedAtStr => ProcessedAt.ToString("HH:mm:ss");
    public string StatusBrush => Status == "completed" ? "#107C10" : "#C42B1C";
    /// <summary>Fragmento del error para la lista (el detalle completo sigue en Error).</summary>
    public string ResumenError
    {
        get
        {
            if (string.IsNullOrEmpty(Error)) return "";
            const int maximo = 100;
            var linea = Error.Length <= maximo ? Error : Error[..maximo] + "…";
            if (!string.IsNullOrEmpty(TextoDiagnosticoCompleto))
                linea += " [doble clic: stack / excepción completa]";
            return linea;
        }
    }
}

/// <summary>Nombres de cola Windows normalizados (trim, sin distinguir mayúsculas) para coincidir con Odoo.</summary>
static class PreferenciaImpresorasDisc
{
    public static HashSet<string> ConjuntoDesdeNombres(IEnumerable<string> nombres) =>
        new(
            nombres.Select(n => n.Trim()).Where(n => n.Length > 0),
            StringComparer.OrdinalIgnoreCase);
}

static class DictExtensions
{
    public static string GetStr(this Dictionary<string, object> dict, string key, string def = "")
    {
        if (!dict.TryGetValue(key, out var val)) return def;
        return val?.ToString() ?? def;
    }

    /// <summary>null si la clave no existe (primera vez: no marcar ninguna hasta que el usuario elija).</summary>
    public static HashSet<string>? CargarPreferenciaImpresoras(Dictionary<string, object> configuracion)
    {
        if (!configuracion.TryGetValue("impresoras_seleccionadas", out var valor))
            return null;
        var lista = ParseListaCadenas(valor).Select(n => n.Trim()).Where(n => n.Length > 0).ToList();
        return new HashSet<string>(lista, StringComparer.OrdinalIgnoreCase);
    }

    static List<string> ParseListaCadenas(object? valor)
    {
        var lista = new List<string>();
        if (valor == null) return lista;
        switch (valor)
        {
            case JArray arregloJson:
                foreach (var item in arregloJson)
                {
                    var texto = item?.ToString();
                    if (!string.IsNullOrEmpty(texto))
                        lista.Add(texto);
                }
                return lista;
            case IEnumerable<object> enumeracionObjeto:
                foreach (var item in enumeracionObjeto)
                {
                    var texto = item?.ToString();
                    if (!string.IsNullOrEmpty(texto))
                        lista.Add(texto);
                }
                return lista;
            case IList listaGenerica:
                foreach (var item in listaGenerica)
                {
                    var texto = item?.ToString();
                    if (!string.IsNullOrEmpty(texto))
                        lista.Add(texto);
                }
                return lista;
            default:
                return lista;
        }
    }
}

static class ConfigManager
{
    const string NombreArchivoLegado = "ae360_print_client_config.json";

    static readonly string CarpetaConfig = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "AE360PrintClient");

    static readonly string RutaConfig = Path.Combine(CarpetaConfig, "config.json");

    static readonly string RutaConfigLegado = Path.Combine(Path.GetTempPath(), NombreArchivoLegado);

    public static string RutaArchivoConfig => RutaConfig;

    public static Dictionary<string, object> Load()
    {
        try
        {
            MigrarConfiguracionDesdeTempSiHaceFalta();
            if (File.Exists(RutaConfig))
            {
                var json = File.ReadAllText(RutaConfig);
                return JsonConvert.DeserializeObject<Dictionary<string, object>>(json)
                    ?? Default();
            }
        }
        catch { }
        return Default();
    }

    public static void Save(Dictionary<string, object> config)
    {
        try
        {
            Directory.CreateDirectory(CarpetaConfig);
            var json = JsonConvert.SerializeObject(config, Formatting.Indented);
            File.WriteAllText(RutaConfig, json);
        }
        catch { }
    }

    static void MigrarConfiguracionDesdeTempSiHaceFalta()
    {
        try
        {
            if (File.Exists(RutaConfig)) return;
            if (!File.Exists(RutaConfigLegado)) return;
            Directory.CreateDirectory(CarpetaConfig);
            File.Copy(RutaConfigLegado, RutaConfig, overwrite: false);
        }
        catch { }
    }

    static Dictionary<string, object> Default()
        => new() { { "odoo_url", "" }, { "client_name", "" }, { "access_token", "" }, { "odoo_login", "" }, { "ws_port", 8765 } };
}

class PrintClient
{
    public string OdooUrl { get; }
    public string ClientName { get; }
    public string? ClientUuid { get; set; }
    public string AccessToken { get; set; }
    public string? OdooLogin { get; set; }
    public int WsPort { get; }
    public bool Running { get; set; }
    public bool Connected { get; set; }
    public List<PrinterInfo> ServerPrinters { get; set; } = new();
    public event Action<JobEntry>? OnJobProcessed;
    /// <summary>Si está definido, sustituye la lista del registro al enviar impresoras a Odoo (selección actual en pantalla).</summary>
    public Func<List<PrinterInfo>>? ObtenerImpresorasSeleccionadasActuales { get; set; }
    private readonly List<PrinterInfo> _selectedPrinters;

    static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(30) };

    public PrintClient(string odooUrl, string clientName, int wsPort, string accessToken, string? odooLogin = null, List<PrinterInfo>? printers = null)
    {
        OdooUrl = odooUrl.TrimEnd('/');
        ClientName = string.IsNullOrEmpty(clientName)
            ? $"Client-{Guid.NewGuid():N}"[..18]
            : clientName;
        WsPort = wsPort;
        AccessToken = accessToken;
        OdooLogin = odooLogin;
        _selectedPrinters = printers ?? new List<PrinterInfo>();
    }

    public async Task<(bool, string)> RegisterAsync()
    {
        try
        {
            var hostname = System.Net.Dns.GetHostName();
            var localIp = System.Net.Dns.GetHostEntry(hostname).AddressList[0].ToString();

            var url = $"{OdooUrl}/api/ae360_print/client/register";
            var printersData = _selectedPrinters.Select(p => new { name = p.Name, type = p.Type }).ToList();
            var data = new { name = ClientName, hostname, ip_address = localIp, access_token = AccessToken, login = OdooLogin, printers = printersData };

            var content = new StringContent(
                JsonConvert.SerializeObject(data), Encoding.UTF8, "application/json");

            Log.Info($"Enviando registro a: {url}");
            var resp = await Http.PostAsync(url, content);
            var body = await resp.Content.ReadAsStringAsync();
            Log.Info($"Respuesta registro: {resp.StatusCode} - {body}");

            if (!resp.IsSuccessStatusCode)
            {
                Log.Error($"Error al registrar: {resp.StatusCode} - {body}");
                return (false, $"HTTP {resp.StatusCode}: {body}");
            }

            var result = JsonConvert.DeserializeObject<Dictionary<string, object>>(body);
            if (result == null)
                return (false, "Respuesta vacía del servidor");

            var success = result.TryGetValue("success", out var s) && (bool)s;
            if (!success)
                return (false, result.GetStr("error", "Error desconocido"));

            ClientUuid = result.GetStr("client_uuid");
            var returnedToken = result.GetStr("access_token");
            if (!string.IsNullOrEmpty(returnedToken))
                AccessToken = returnedToken;
            
            // Cargar impresoras que el server confirmó
            if (result.TryGetValue("printers", out var printersObj))
            {
                var printers = printersObj as JArray;
                if (printers != null)
                {
                    foreach (JObject p in printers)
                    {
                        ServerPrinters.Add(new PrinterInfo
                        {
                            Name = p["name"]?.ToString() ?? "",
                            Type = p["type"]?.ToString() ?? "unknown"
                        });
                    }
                }
            }
            
            Log.Info($"Cliente registrado: {ClientUuid} con {ServerPrinters.Count} impresoras");
            return (true, "");
        }
        catch (Exception ex)
        {
            Log.Error($"Error al registrar: {ex.Message}");
            return (false, ex.Message);
        }
    }

    public async Task<bool> HeartbeatAsync()
    {
        if (ClientUuid == null) return false;
        try
        {
            var url = $"{OdooUrl}/api/ae360_print/client/{ClientUuid}/heartbeat";
            var req = new HttpRequestMessage(HttpMethod.Post, url);
            req.Content = new StringContent("{}", Encoding.UTF8, "application/json");
            req.Headers.Add("X-Access-Token", AccessToken);
            req.Headers.Add("X-Client-UUID", ClientUuid);
            var resp = await Http.SendAsync(req);
            var body = await resp.Content.ReadAsStringAsync();
            Log.Info($"Heartbeat: {resp.StatusCode}");
            if (!resp.IsSuccessStatusCode) return false;
            try
            {
                var result = JsonConvert.DeserializeObject<Dictionary<string, object>>(body);
                if (result != null && result.TryGetValue("success", out var successObj))
                {
                    if (successObj is bool successBool)
                        return successBool;
                    if (successObj is string successStr && bool.TryParse(successStr, out var parsed))
                        return parsed;
                }
            }
            catch { }
            return false;
        }
        catch (Exception ex)
        {
            Log.Error($"Error en heartbeat: {ex.Message}");
            return false;
        }
    }

    public async Task PollJobsAsync()
    {
        if (ClientUuid == null) return;
        try
        {
            var url = $"{OdooUrl}/api/ae360_print/client/{ClientUuid}/jobs";
            var req = new HttpRequestMessage(HttpMethod.Get, url);
            req.Headers.Add("X-Access-Token", AccessToken);
            req.Headers.Add("X-Client-UUID", ClientUuid);
            var resp = await Http.SendAsync(req);
            if (!resp.IsSuccessStatusCode)
            {
                var cuerpoError = await resp.Content.ReadAsStringAsync();
                Log.Error($"Consulta de trabajos HTTP {(int)resp.StatusCode} {resp.StatusCode}: {cuerpoError}");
                return;
            }

            var body = await resp.Content.ReadAsStringAsync();
            var result = JsonConvert.DeserializeObject<Dictionary<string, object>>(body);
            if (result == null)
            {
                Log.Error("Consulta de trabajos: respuesta JSON vacía o no reconocida.");
                return;
            }

            if (!LeerExitoJson(result, out var mensajeFallo))
            {
                if (!string.IsNullOrEmpty(mensajeFallo))
                    Log.Error($"Consulta de trabajos: servidor respondió error: {mensajeFallo}");
                return;
            }

            if (result["jobs"] is not JArray trabajos)
                return;

            foreach (var token in trabajos)
            {
                if (token is not JObject trabajoJson) continue;
                await ProcesarUnTrabajoAsync(trabajoJson);
            }
        }
        catch (Exception ex)
        {
            Log.Error($"Error en polling de trabajos: {FormateadorErroresImpresion.DescribirExcepcion(ex)}");
        }
    }

    static bool LeerExitoJson(Dictionary<string, object> resultado, out string mensajeError)
    {
        mensajeError = "";
        if (!resultado.TryGetValue("success", out var valorExito))
            return false;
        var exito = valorExito switch
        {
            bool b => b,
            long l => l != 0,
            int i => i != 0,
            string s => bool.TryParse(s, out var p) && p,
            JValue jv => jv.Type == JTokenType.Boolean ? jv.Value<bool>() : bool.TryParse(jv.ToString(), out var p2) && p2,
            _ => false
        };
        if (!exito && resultado.TryGetValue("error", out var err))
            mensajeError = err?.ToString() ?? "";
        return exito;
    }

    async Task ProcesarUnTrabajoAsync(JObject trabajoJson)
    {
        var uuidTrabajo = trabajoJson["job_uuid"]?.ToString() ?? "";
        if (string.IsNullOrWhiteSpace(uuidTrabajo))
        {
            Log.Error("Trabajo ignorado: falta job_uuid en el JSON recibido de Odoo.");
            return;
        }

        var tituloTrabajo = trabajoJson["title"]?.ToString() ?? "Sin título";
        var nombreImpresora = trabajoJson["printer_name"]?.ToString() ?? "";
        var contenidoB64 = trabajoJson["content"]?.ToString() ?? "";
        var tipoContenido = trabajoJson["content_type"]?.ToString() ?? "raw";

        Log.Info($"Trabajo recibido: {uuidTrabajo} → impresora «{nombreImpresora}», tipo={tipoContenido}, base64≈{contenidoB64.Length} caracteres");

        string estado;
        string? textoError;
        string? textoDiagnosticoCompleto = null;

        try
        {
            if (string.IsNullOrWhiteSpace(contenidoB64))
            {
                textoError = "El trabajo llegó sin contenido (campo content vacío en la respuesta de Odoo).";
                estado = "failed";
                Log.Error($"Trabajo {uuidTrabajo}: {textoError}");
                await ReportJobStatusAsync(uuidTrabajo, estado, textoError);
                NotificarTrabajoEnUi(uuidTrabajo, tituloTrabajo, nombreImpresora, estado, textoError, null);
                return;
            }

            byte[] bytesContenido;
            try
            {
                var base64Limpio = contenidoB64.Trim().Replace("\n", "").Replace("\r", "").Replace(" ", "");
                bytesContenido = Convert.FromBase64String(base64Limpio);
            }
            catch (FormatException ex)
            {
                textoError = FormateadorErroresImpresion.DescribirExcepcion(ex);
                estado = "failed";
                textoDiagnosticoCompleto = ex.ToString();
                Log.Error($"Trabajo {uuidTrabajo}: {textoError}\n{textoDiagnosticoCompleto}");
                await ReportJobStatusAsync(uuidTrabajo, estado, textoError);
                NotificarTrabajoEnUi(uuidTrabajo, tituloTrabajo, nombreImpresora, estado, textoError, textoDiagnosticoCompleto);
                return;
            }

            var (ok, errorImpresion, trazaInternaImpresion) = PrintRaw(nombreImpresora, bytesContenido, tipoContenido);
            estado = ok ? "completed" : "failed";
            textoError = errorImpresion;
            if (!ok)
            {
                textoDiagnosticoCompleto = trazaInternaImpresion
                    ?? FormateadorErroresImpresion.TrazaParaFalloSpoolerWin32(textoError ?? "");
                Log.Error($"Trabajo {uuidTrabajo} falló al imprimir: {textoError}\n{textoDiagnosticoCompleto}");
            }
        }
        catch (Exception ex)
        {
            estado = "failed";
            textoError = FormateadorErroresImpresion.DescribirExcepcion(ex);
            textoDiagnosticoCompleto = ex.ToString();
            Log.Error($"Trabajo {uuidTrabajo}: excepción no controlada: {textoError}\n{textoDiagnosticoCompleto}");
        }

        await ReportJobStatusAsync(uuidTrabajo, estado, textoError);
        NotificarTrabajoEnUi(uuidTrabajo, tituloTrabajo, nombreImpresora, estado, textoError ?? "", textoDiagnosticoCompleto);
    }

    void NotificarTrabajoEnUi(
        string uuidTrabajo,
        string tituloTrabajo,
        string nombreImpresora,
        string estado,
        string textoError,
        string? textoDiagnosticoCompleto)
    {
        OnJobProcessed?.Invoke(new JobEntry
        {
            JobUuid = uuidTrabajo,
            JobTitle = string.IsNullOrEmpty(tituloTrabajo) ? "—" : tituloTrabajo,
            PrinterName = nombreImpresora,
            Status = estado,
            ProcessedAt = DateTime.Now,
            Error = textoError,
            TextoDiagnosticoCompleto = textoDiagnosticoCompleto ?? ""
        });
    }

    /// <returns>éxito, mensaje de error si aplica, conteo devuelto por Odoo, cantidad enviada en el JSON.</returns>
    public async Task<(bool exito, string? error, int? conteoOdoo, int enviadas)> PushPrintersToServerAsync()
    {
        if (ClientUuid == null)
            return (false, "Sin UUID de cliente", null, 0);
        try
        {
            List<PrinterInfo> toSend;
            if (ObtenerImpresorasSeleccionadasActuales != null)
                toSend = ObtenerImpresorasSeleccionadasActuales();
            else
                toSend = _selectedPrinters.Count > 0 ? _selectedPrinters : GetAvailablePrinters();

            var url = $"{OdooUrl}/api/ae360_print/client/{ClientUuid}/printers";
            var printersPayload = toSend.Select((p, i) => new
            {
                name = p.Name,
                type = string.IsNullOrEmpty(p.Type) ? "windows" : p.Type,
                is_default = i == 0
            }).ToList();
            var body = JsonConvert.SerializeObject(new { printers = printersPayload });
            var req = new HttpRequestMessage(HttpMethod.Post, url)
            {
                Content = new StringContent(body, Encoding.UTF8, "application/json")
            };
            req.Headers.Add("X-Access-Token", AccessToken);
            req.Headers.Add("X-Client-UUID", ClientUuid);
            var resp = await Http.SendAsync(req);
            var cuerpo = await resp.Content.ReadAsStringAsync();
            if (!resp.IsSuccessStatusCode)
            {
                Log.Error($"sync_printers HTTP {resp.StatusCode}: {cuerpo}");
                return (false, $"HTTP {(int)resp.StatusCode}: {cuerpo}", null, toSend.Count);
            }

            var resultado = JsonConvert.DeserializeObject<Dictionary<string, object>>(cuerpo);
            if (resultado == null)
                return (false, "Respuesta JSON vacía", null, toSend.Count);

            if (!LeerExitoJson(resultado, out var mensajeFallo))
            {
                var detalle = string.IsNullOrEmpty(mensajeFallo) ? "success=false en respuesta" : mensajeFallo;
                Log.Error($"sync_printers: Odoo respondió error: {detalle}");
                return (false, detalle, null, toSend.Count);
            }

            var conteo = LeerEnteroRespuestaJson(resultado, "printers_count");
            Log.Info($"Impresoras sincronizadas con Odoo: enviadas={toSend.Count}, printers_count={conteo?.ToString() ?? "—"}.");
            return (true, null, conteo, toSend.Count);
        }
        catch (Exception ex)
        {
            Log.Error($"sync_printers: {ex.Message}");
            return (false, ex.Message, null, 0);
        }
    }

    static int? LeerEnteroRespuestaJson(Dictionary<string, object> resultado, string clave)
    {
        if (!resultado.TryGetValue(clave, out var valor) || valor == null)
            return null;
        return valor switch
        {
            int i => i,
            long l => (int)l,
            JValue jv when jv.Type == JTokenType.Integer => jv.Value<int>(),
            _ => int.TryParse(valor.ToString(), out var n) ? n : null
        };
    }

    public async Task SyncPrintersAsync()
    {
        if (ClientUuid == null) return;
        try
        {
            var url = $"{OdooUrl}/api/ae360_print/client/{ClientUuid}/info";
            var req = new HttpRequestMessage(HttpMethod.Get, url);
            req.Headers.Add("X-Access-Token", AccessToken);
            req.Headers.Add("X-Client-UUID", ClientUuid);
            var resp = await Http.SendAsync(req);
            if (!resp.IsSuccessStatusCode) return;

            var body = await resp.Content.ReadAsStringAsync();
            var result = JsonConvert.DeserializeObject<Dictionary<string, object>>(body);
            if (result == null) return;

            if (!result.TryGetValue("client", out var clientObj)) return;
            var clientInfo = clientObj as JObject;
            if (clientInfo == null) return;

            var serverPrinters = clientInfo["printers"] as JArray;
            if (serverPrinters == null) return;

            // Mapear impresoras del servidor a PrinterInfo para que el cliente sepa qué tiene
            var serverPrinterList = new List<PrinterInfo>();
            foreach (JObject p in serverPrinters)
            {
                serverPrinterList.Add(new PrinterInfo
                {
                    Name = p["name"]?.ToString() ?? "",
                    Type = p["type"]?.ToString() ?? "unknown"
                });
            }
            ServerPrinters = serverPrinterList;
        }
        catch (Exception ex)
        {
            Log.Error($"Error sincronizando impresoras: {ex.Message}");
        }
    }

    public async Task<bool> ReportJobStatusAsync(string jobUuid, string state, string? errorMessage = null)
    {
        if (ClientUuid == null) return false;
        try
        {
            var url = $"{OdooUrl}/api/ae360_print/client/{ClientUuid}/job/{jobUuid}/status";
            var data = new Dictionary<string, object> { { "state", state } };
            if (errorMessage != null) data["error_message"] = errorMessage;

            var req = new HttpRequestMessage(HttpMethod.Post, url);
            req.Content = new StringContent(
                JsonConvert.SerializeObject(data), Encoding.UTF8, "application/json");
            req.Headers.Add("X-Access-Token", AccessToken);
            req.Headers.Add("X-Client-UUID", ClientUuid);
            var resp = await Http.SendAsync(req);
            if (!resp.IsSuccessStatusCode)
            {
                var body = await resp.Content.ReadAsStringAsync();
                Log.Error($"ReportJobStatus HTTP {resp.StatusCode}: {body}");
                return false;
            }
            return true;
        }
        catch (Exception ex)
        {
            Log.Error($"ReportJobStatus error: {ex.Message}");
            return false;
        }
    }

    public static List<PrinterInfo> GetAvailablePrinters()
    {
        var printers = new List<PrinterInfo>();
        try
        {
            if (RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            {
                foreach (string name in System.Drawing.Printing.PrinterSettings.InstalledPrinters)
                    printers.Add(new PrinterInfo { Name = name, Type = "windows" });
            }
        }
        catch (Exception ex)
        {
            Log.Error($"Error detectando impresoras: {ex.Message}");
        }
        return printers;
    }

    public List<PrinterInfo> GetPrinters() => GetAvailablePrinters();

    /// <summary>Tercer valor: traza capturada en la cola Win32 (solo si el fallo fue en SendRawToPrinter).</summary>
    public (bool ok, string? mensajeError, string? textoDiagnosticoInterno) PrintRaw(string printerName, byte[] content, string tipoContenido)
    {
        if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
            return (false, "La impresión RAW solo está disponible en Windows. Este ejecutable debe ejecutarse en la estación Windows donde está la impresora.", null);

        var tipo = (tipoContenido ?? "raw").Trim().ToLowerInvariant();
        if (tipo == "pdf")
        {
            if (content == null || content.Length == 0)
                return (false, "El trabajo no trae datos (contenido vacío). Revise el registro del trabajo en Odoo.", null);

            var configuracionImpresoraPdf = new System.Drawing.Printing.PrinterSettings { PrinterName = printerName };
            if (!configuracionImpresoraPdf.IsValid)
            {
                return (false,
                    $"No existe una impresora instalada con el nombre exacto «{printerName}». " +
                    "Compruebe el nombre en Windows (Panel de control) y que coincida con el enviado desde Odoo.",
                    null);
            }

            return EnviarPdfMedianteShellPrintTo(printerName, content);
        }

        if (content == null || content.Length == 0)
            return (false, "El trabajo no trae datos (contenido vacío). Revise el registro del trabajo en Odoo.", null);

        if (IsVirtualPortPrinter(printerName))
        {
            return (false,
                $"La impresora «{printerName}» usa un puerto virtual (archivo, redirección o similar). " +
                "Windows no permite enviar RAW automáticamente a ese tipo de cola. Elija una impresora con puerto local (USB, WSD, TCP/IP) o cambie el puerto en Windows.",
                null);
        }

        var settings = new System.Drawing.Printing.PrinterSettings { PrinterName = printerName };
        if (!settings.IsValid)
        {
            return (false,
                $"No existe una impresora instalada con el nombre exacto «{printerName}». " +
                "Compruebe el nombre en Windows (Panel de control) y que coincida con el enviado desde Odoo.",
                null);
        }

        return SendRawToPrinter(printerName, content);
    }

    bool IsVirtualPortPrinter(string printerName)
    {
        if (!OpenPrinter(printerName + ",PrinterAD", out var hPrinter, IntPtr.Zero))
            return false;
        try
        {
            var needed = 0;
            GetPrinter(hPrinter, 5, IntPtr.Zero, 0, ref needed);
            if (needed <= 0) return false;
            var buf = Marshal.AllocHGlobal(needed);
            try
            {
                if (!GetPrinter(hPrinter, 5, buf, needed, ref needed))
                    return false;
                var info5 = Marshal.PtrToStructure<PRINTER_INFO_5>(buf);
                var port = info5.pPortName ?? "";

                if ((info5.Attributes & 0x20000) != 0)
                    return true;
                if (port.Equals("FILE:", StringComparison.OrdinalIgnoreCase))
                    return true;
                if (port.StartsWith("FILE:", StringComparison.OrdinalIgnoreCase))
                    return true;
                if (port.Equals("PORTPROMPT:", StringComparison.OrdinalIgnoreCase))
                    return true;
                if (port.StartsWith("PORTPROMPT:", StringComparison.OrdinalIgnoreCase))
                    return true;
                if (port.StartsWith("\\\\")) return true;
                if (port.Contains(":\\") && !port.StartsWith("LPT") && !port.StartsWith("COM"))
                    return true;
            }
            finally
            {
                Marshal.FreeHGlobal(buf);
            }
        }
        finally
        {
            ClosePrinter(hPrinter);
        }
        return false;
    }

    [DllImport("winspool.drv", CharSet = CharSet.Auto, SetLastError = true)]
    static extern bool GetPrinter(IntPtr hPrinter, int level, IntPtr pPrinter, int cbBuf, ref int pcbNeeded);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    struct PRINTER_INFO_5
    {
        public string pPortName;
        public string pPrinterName;
        public uint Attributes;
    }

    [DllImport("winspool.drv", CharSet = CharSet.Auto, SetLastError = true)]
    static extern bool OpenPrinter(string pPrinterName, out IntPtr hPrinter, IntPtr pDefault);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool ClosePrinter(IntPtr hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool StartDocPrinter(IntPtr hPrinter, int level, ref DOC_INFO_1 pDocInfo);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool EndDocPrinter(IntPtr hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool StartPagePrinter(IntPtr hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool EndPagePrinter(IntPtr hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    static extern bool WritePrinter(IntPtr hPrinter, byte[] pBuf, int cbBuf, out int pcWritten);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    struct PRINTER_INFO_2
    {
        public string? pServerName;
        public string? pPrinterName;
        public string? pShareName;
        public string? pPortName;
        public string? pDriverName;
        public string? pComment;
        public string? pLocation;
        public IntPtr pDevMode;
        public string? pSepFile;
        public string? pPrintProcessor;
        public string? pDatatype;
        public string? pParameters;
        public IntPtr pSecurityDescriptor;
        public uint Attributes;
        public uint Priority;
        public uint DefaultPriority;
        public uint StartTime;
        public uint UntilTime;
        public uint Status;
        public uint cJobs;
        public uint AveragePPM;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    struct DOC_INFO_1
    {
        public string pDocName;
        public string pOutputFile;
        public string? pDatatype;
    }

    const int CodigoWin32TipoDatosInvalido = 1804;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    struct DATATYPES_INFO_1
    {
        public string pName;
    }

    [DllImport("winspool.drv", CharSet = CharSet.Auto, SetLastError = true)]
    static extern bool EnumPrintProcessorDatatypes(
        string? nombreServidor,
        string nombreProcesadorImpresion,
        uint nivel,
        IntPtr buffer,
        int tamañoBuffer,
        ref int bytesNecesarios,
        ref int cantidadDevueltos);

    static bool TryLeerInfoNivel2(IntPtr hImpresora, out string? tipoPredeterminado, out string? nombreProcesadorImpresion)
    {
        tipoPredeterminado = null;
        nombreProcesadorImpresion = null;
        var bytesNecesarios = 0;
        GetPrinter(hImpresora, 2, IntPtr.Zero, 0, ref bytesNecesarios);
        if (bytesNecesarios <= 0)
            return false;
        var buffer = Marshal.AllocHGlobal(bytesNecesarios);
        try
        {
            var tamano = bytesNecesarios;
            if (!GetPrinter(hImpresora, 2, buffer, tamano, ref tamano))
                return false;
            var info = Marshal.PtrToStructure<PRINTER_INFO_2>(buffer);
            if (!string.IsNullOrWhiteSpace(info.pDatatype))
                tipoPredeterminado = info.pDatatype.Trim();
            if (!string.IsNullOrWhiteSpace(info.pPrintProcessor))
                nombreProcesadorImpresion = info.pPrintProcessor.Trim();
            return true;
        }
        finally
        {
            Marshal.FreeHGlobal(buffer);
        }
    }

    static List<string> EnumerarTiposDatosProcesadorImpresion(string nombreProcesadorImpresion)
    {
        var lista = new List<string>();
        if (string.IsNullOrWhiteSpace(nombreProcesadorImpresion))
            return lista;
        var nombre = nombreProcesadorImpresion.Trim();
        var necesario = 0;
        var devueltos = 0;
        EnumPrintProcessorDatatypes(null, nombre, 1, IntPtr.Zero, 0, ref necesario, ref devueltos);
        if (necesario <= 0)
            return lista;
        var buffer = Marshal.AllocHGlobal(necesario);
        try
        {
            var tamBuffer = necesario;
            devueltos = 0;
            if (!EnumPrintProcessorDatatypes(null, nombre, 1, buffer, tamBuffer, ref tamBuffer, ref devueltos) || devueltos <= 0)
                return lista;
            var paso = Marshal.SizeOf<DATATYPES_INFO_1>();
            for (var i = 0; i < devueltos; i++)
            {
                var entrada = Marshal.PtrToStructure<DATATYPES_INFO_1>(IntPtr.Add(buffer, i * paso));
                if (!string.IsNullOrEmpty(entrada.pName))
                    lista.Add(entrada.pName.Trim());
            }
        }
        catch
        {
            /* API opcional; no bloquear impresión */
        }
        finally
        {
            Marshal.FreeHGlobal(buffer);
        }
        return lista;
    }

    static IEnumerable<string> OrdenarTiposDatosParaPruebaDirecta(IEnumerable<string> tipos) =>
        tipos
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .OrderBy(t =>
            {
                var u = t.ToUpperInvariant();
                if (u == "RAW") return 0;
                if (u.Contains("RAW")) return 1;
                if (u.Contains("PASS") || u.Contains("PASSTHRU")) return 2;
                if (u.Contains("TEXT")) return 8;
                return 15;
            })
            .ThenBy(t => t, StringComparer.OrdinalIgnoreCase);

    /// <summary>Envía un PDF a la cola con la acción shell «printto» (adecuado para Microsoft Print to PDF y similares).</summary>
    static (bool ok, string? mensajeError, string? textoDiagnosticoInterno) EnviarPdfMedianteShellPrintTo(string nombreImpresora, byte[] bytesPdf)
    {
        if (bytesPdf.Length < 5 ||
            bytesPdf[0] != (byte)'%' || bytesPdf[1] != (byte)'P' || bytesPdf[2] != (byte)'D' || bytesPdf[3] != (byte)'F')
        {
            return (false,
                "El contenido no parece un PDF válido (falta la cabecera %PDF). En Odoo use «PDF» como formato hacia el agente para colas virtuales.",
                null);
        }

        var carpetaTemporal = Path.Combine(Path.GetTempPath(), "AE360PrintClient");
        try
        {
            Directory.CreateDirectory(carpetaTemporal);
        }
        catch (Exception ex)
        {
            return (false, $"No se pudo crear la carpeta temporal para el PDF: {ex.Message}", ex.ToString());
        }

        var rutaArchivoPdf = Path.Combine(carpetaTemporal, $"ae360_{Guid.NewGuid():N}.pdf");
        try
        {
            File.WriteAllBytes(rutaArchivoPdf, bytesPdf);
        }
        catch (Exception ex)
        {
            return (false, $"No se pudo escribir el archivo PDF temporal: {ex.Message}", ex.ToString());
        }

        try
        {
            var inicioProceso = new ProcessStartInfo
            {
                FileName = rutaArchivoPdf,
                Verb = "printto",
                Arguments = $"\"{nombreImpresora}\"",
                UseShellExecute = true,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
            };

            using var proceso = Process.Start(inicioProceso);
            if (proceso == null)
            {
                return (false,
                    "Windows no inició el proceso de impresión del PDF (printto). Compruebe la aplicación predeterminada para archivos .pdf.",
                    null);
            }

            try
            {
                proceso.WaitForExit(120_000);
            }
            catch (Exception ex)
            {
                return (false, $"Error al esperar la impresión del PDF: {ex.Message}", ex.ToString());
            }

            if (proceso.ExitCode != 0)
                Log.Info($"printto terminó con código {proceso.ExitCode} para «{nombreImpresora}».");
        }
        catch (Exception ex)
        {
            return (false, $"No se pudo lanzar la impresión del PDF: {ex.Message}", ex.ToString());
        }
        finally
        {
            try
            {
                Thread.Sleep(800);
                File.Delete(rutaArchivoPdf);
            }
            catch
            {
                // El spooler puede seguir leyendo el archivo; se ignora si no se puede borrar.
            }
        }

        return (true, null, null);
    }

    (bool ok, string? mensajeError, string? textoDiagnosticoInterno) SendRawToPrinter(string nombreImpresora, byte[] datos)
    {
        string TrazaEnColaImpresion()
        {
            return FormateadorErroresImpresion.BloqueTrazaInternaCola(
                nombreImpresora,
                new StackTrace(skipFrames: 1, fNeedFileInfo: true));
        }

        if (!OpenPrinter(nombreImpresora, out var hImpresora, IntPtr.Zero))
        {
            var codigo = Marshal.GetLastWin32Error();
            var mensaje = $"No se pudo abrir la impresora «{nombreImpresora}». Código Windows {codigo}: {FormateadorErroresImpresion.ObtenerMensajeWin32(codigo)}";
            return (false, mensaje, TrazaEnColaImpresion());
        }

        try
        {
            var candidatosTipoDatos = new List<string?>();
            void AgregarSiNuevo(string? tipo)
            {
                foreach (var existente in candidatosTipoDatos)
                {
                    if (existente == null && tipo == null)
                        return;
                    if (existente != null && tipo != null && existente.Equals(tipo, StringComparison.OrdinalIgnoreCase))
                        return;
                }
                candidatosTipoDatos.Add(tipo);
            }

            AgregarSiNuevo("RAW");
            if (TryLeerInfoNivel2(hImpresora, out var tipoPredeterminado, out var nombreProcesador))
            {
                if (!string.IsNullOrEmpty(tipoPredeterminado))
                    AgregarSiNuevo(tipoPredeterminado);
                foreach (var t in OrdenarTiposDatosParaPruebaDirecta(
                             EnumerarTiposDatosProcesadorImpresion(nombreProcesador ?? "")))
                    AgregarSiNuevo(t);
            }
            AgregarSiNuevo(null);
            AgregarSiNuevo("");

            var lineasIntento = new List<string>();

            foreach (var tipoDatos in candidatosTipoDatos)
            {
                var di = new DOC_INFO_1
                {
                    pDocName = "AE360 Print Job",
                    pOutputFile = null!,
                    pDatatype = tipoDatos
                };

                if (!StartDocPrinter(hImpresora, 1, ref di))
                {
                    var codigo = Marshal.GetLastWin32Error();
                    var etiqueta = tipoDatos switch
                    {
                        null => "NULL (predeterminado del controlador)",
                        "" => "cadena vacía",
                        _ => $"«{tipoDatos}»"
                    };
                    lineasIntento.Add($"{etiqueta} → código {codigo}: {FormateadorErroresImpresion.ObtenerMensajeWin32(codigo)}");
                    if (codigo == CodigoWin32TipoDatosInvalido)
                        continue;
                    var mensaje = FormateadorErroresImpresion.MensajeFalloStartDocPrinter(codigo, nombreImpresora);
                    return (false, mensaje, TrazaEnColaImpresion());
                }

                try
                {
                    if (!StartPagePrinter(hImpresora))
                    {
                        var codigo = Marshal.GetLastWin32Error();
                        var mensaje = $"No se pudo iniciar la página. Código {codigo}: {FormateadorErroresImpresion.ObtenerMensajeWin32(codigo)}";
                        return (false, mensaje, TrazaEnColaImpresion());
                    }

                    var paginaIniciada = true;
                    try
                    {
                        if (!WritePrinter(hImpresora, datos, datos.Length, out int bytesEscritos))
                        {
                            var codigo = Marshal.GetLastWin32Error();
                            var mensaje = $"Fallo al enviar datos a la impresora ({datos.Length} bytes, escritos: {bytesEscritos}). Código {codigo}: {FormateadorErroresImpresion.ObtenerMensajeWin32(codigo)}";
                            return (false, mensaje, TrazaEnColaImpresion());
                        }

                        if (!EndPagePrinter(hImpresora))
                        {
                            var codigo = Marshal.GetLastWin32Error();
                            var mensaje = $"Fallo al finalizar la página. Código {codigo}: {FormateadorErroresImpresion.ObtenerMensajeWin32(codigo)}";
                            return (false, mensaje, TrazaEnColaImpresion());
                        }

                        paginaIniciada = false;
                    }
                    finally
                    {
                        if (paginaIniciada)
                            EndPagePrinter(hImpresora);
                    }

                    var etiquetaOk = tipoDatos switch
                    {
                        null => "predeterminado del controlador",
                        "" => "cadena vacía",
                        _ => tipoDatos
                    };
                    Log.Info($"Datos enviados a «{nombreImpresora}» con tipo de datos de cola: {etiquetaOk}");
                    return (true, null, null);
                }
                finally
                {
                    EndDocPrinter(hImpresora);
                }
            }

            var textoFallos = new StringBuilder();
            textoFallos.AppendLine("No se pudo iniciar el documento: ningún tipo de datos fue aceptado en StartDocPrinter.");
            textoFallos.AppendLine("Intentos:");
            foreach (var linea in lineasIntento)
                textoFallos.AppendLine(" • " + linea);
            textoFallos.AppendLine();
            textoFallos.AppendLine("Si todos muestran 1804, el controlador no declara un tipo compatible con paso directo de bytes; pruebe el controlador del fabricante o revise «Propiedades de impresora» en Windows.");
            return (false, textoFallos.ToString().TrimEnd(), TrazaEnColaImpresion());
        }
        finally
        {
            ClosePrinter(hImpresora);
        }
    }
}

/// <summary>Textos claros para el usuario y mensajes Win32 correctos (StringBuilder en P/Invoke).</summary>
static class FormateadorErroresImpresion
{
    const int FormatoMensajeDesdeSistema = 0x1000;
    const int FormatoMensajeIgnorarInserciones = 0x200;

    /// <summary>Exportación real en kernel32; el nombre del método en C# puede ser otro.</summary>
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, EntryPoint = "FormatMessageW", SetLastError = true)]
    static extern int InvocarFormatMessage(
        int banderas,
        IntPtr origen,
        int idMensaje,
        int idioma,
        StringBuilder buferSalida,
        int tamanoBufer,
        IntPtr argumentos);

    public static string ObtenerMensajeWin32(int codigoError)
    {
        if (codigoError == 0)
            return "Sin código de error adicional.";
        try
        {
            var buferSalida = new StringBuilder(1024);
            var largo = InvocarFormatMessage(
                FormatoMensajeDesdeSistema | FormatoMensajeIgnorarInserciones,
                IntPtr.Zero,
                codigoError,
                0,
                buferSalida,
                buferSalida.Capacity,
                IntPtr.Zero);
            if (largo == 0)
                return $"Código {codigoError} (el sistema no devolvió texto).";
            return buferSalida.ToString().TrimEnd('\0', '\r', '\n', ' ');
        }
        catch (EntryPointNotFoundException ex)
        {
            return $"Código {codigoError} (no se pudo obtener el texto del sistema: {ex.Message})";
        }
    }

    public static string DescribirExcepcion(Exception ex)
    {
        if (ex is FormatException)
            return "El contenido del trabajo no es Base64 válido. Revise que Odoo envíe el binario codificado en Base64 (campo content del API /jobs).";

        var partes = new List<string> { $"{ex.GetType().Name}: {ex.Message}" };
        for (var interna = ex.InnerException; interna != null; interna = interna.InnerException)
            partes.Add($"Causa interna: {interna.GetType().Name}: {interna.Message}");
        return string.Join(" → ", partes);
    }

    /// <summary>
    /// Cuando Windows devuelve error por API (bool false) no hay excepción .NET; se adjunta traza para depuración.
    /// </summary>
    public static string TrazaParaFalloSpoolerWin32(string mensajeResumidoUsuario)
    {
        var sb = new StringBuilder();
        sb.AppendLine("No se lanzó una excepción administrada en .NET: el fallo lo devolvió la cola de impresión (Win32).");
        sb.AppendLine("La traza siguiente es solo referencia (si falló antes de la cola Win32, puede mostrar tareas HTTP).");
        sb.AppendLine();
        sb.AppendLine($"Versión cliente: {InformacionVersionCliente.LineaCorta}");
        sb.AppendLine();
        sb.AppendLine("Mensaje:");
        sb.AppendLine(mensajeResumidoUsuario);
        sb.AppendLine();
        sb.AppendLine("--- StackTrace (referencia interna) ---");
        sb.Append(new StackTrace(skipFrames: 1, fNeedFileInfo: true).ToString());
        return sb.ToString();
    }

    const int CodigoWin32TipoDatoInvalido = 1804;

    /// <summary>Falla típica en StartDocPrinter con pDatatype «RAW»: drivers PDF/XPS no lo soportan.</summary>
    public static string MensajeFalloStartDocPrinter(int codigoWin32, string nombreImpresora)
    {
        var texto = new StringBuilder();
        texto.Append("No se pudo iniciar el documento en la cola (StartDocPrinter con tipo de datos «RAW»). ");
        texto.Append($"Código {codigoWin32}: {ObtenerMensajeWin32(codigoWin32)}");

        if (codigoWin32 == CodigoWin32TipoDatoInvalido)
        {
            texto.AppendLine();
            texto.AppendLine();
            texto.AppendLine("Interpretación: ERROR_INVALID_DATATYPE (1804). El driver de esa cola no acepta el tipo de datos RAW que usa la impresión directa.");
            texto.AppendLine("Colas como «Microsoft Print to PDF» o «Microsoft XPS Document Writer» no reciben bytes RAW del fabricante; use la impresora física configurada en Windows para impresión directa.");
            texto.AppendLine("En Odoo, elija como destino el nombre exacto de esa cola o cambie la impresora del trabajo.");
            if (nombreImpresora.Contains("PDF", StringComparison.OrdinalIgnoreCase))
                texto.AppendLine("(Nombre de cola contiene «PDF»: no es un destino válido para pruebas RAW.)");
        }

        return texto.ToString();
    }

    /// <summary>Traza tomada dentro de SendRawToPrinter (no incluye el ruido asíncrono de HttpClient).</summary>
    public static string BloqueTrazaInternaCola(string nombreImpresora, StackTrace trazaColaImpresion)
    {
        var sb = new StringBuilder();
        sb.AppendLine("Diagnóstico interno: fallo en la API Win32 de impresión (OpenPrinter / StartDocPrinter / WritePrinter).");
        sb.AppendLine("La traza empieza en SendRawToPrinter; no es una excepción del sistema de impresión, solo referencia de código.");
        sb.AppendLine();
        sb.AppendLine($"Versión cliente: {InformacionVersionCliente.LineaCorta}");
        sb.AppendLine($"Impresora: {nombreImpresora}");
        sb.AppendLine();
        sb.AppendLine("--- StackTrace (desde la cola Win32) ---");
        sb.Append(trazaColaImpresion.ToString());
        return sb.ToString();
    }
}

static class Log
{
    public static string LogPath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "AE360PrintClient",
        "client.log");

    public static event Action<string, string>? OnNewEntry;

    public static void Info(string msg) => Write("INFO", msg);
    public static void Error(string msg) => Write("ERROR", msg);

    static void Write(string level, string msg)
    {
        try
        {
            var line = $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} - {level} - {msg}";
            File.AppendAllText(LogPath, line + Environment.NewLine);
            OnNewEntry?.Invoke(level, line);
        }
        catch { }
    }

    public static List<LogEntry> ReadEntries()
    {
        var entries = new List<LogEntry>();
        if (!File.Exists(LogPath)) return entries;
        var lines = File.ReadAllLines(LogPath);
        foreach (var line in lines)
        {
            var match = Regex.Match(line, @"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) - (INFO|ERROR) - (.+)$");
            if (match.Success)
            {
                entries.Add(new LogEntry
                {
                    Timestamp = match.Groups[1].Value,
                    Level = match.Groups[2].Value,
                    Message = match.Groups[3].Value
                });
            }
            else
            {
                entries.Add(new LogEntry { Message = line });
            }
        }
        return entries;
    }

    public static void Clear()
    {
        try { File.WriteAllText(LogPath, ""); } catch { }
    }
}
