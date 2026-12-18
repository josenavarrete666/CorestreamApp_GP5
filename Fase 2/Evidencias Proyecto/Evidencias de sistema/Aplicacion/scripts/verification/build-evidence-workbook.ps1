# Construye el informe Excel de una ronda de pruebas y su versión PDF a partir de evidencia-datos.json (evidence-report.mjs).
# Usa Microsoft Excel instalado (COM): las fórmulas las calcula Excel y el archivo queda listo para abrir.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verification/build-evidence-workbook.ps1 -Folder "<carpeta de evidencias>"
param([Parameter(Mandatory = $true)][string]$Folder)

$ErrorActionPreference = 'Stop'
$data = Get-Content -Raw -Encoding UTF8 (Join-Path $Folder 'evidencia-datos.json') | ConvertFrom-Json
$output = Join-Path $Folder ("Informe de pruebas CoreStream " + $data.resumen.fecha + ".xlsx")

$navy = 0x4A3224          # RGB(36,50,74) en el orden BGR de Excel
$white = 0xFFFFFF
$line = 0xF0E5DF          # RGB(223,229,240)
$muted = 0x80695D         # RGB(93,105,128)

# -AsText guarda todo como texto: evita que Excel convierta «401» o «2026-11-25» en número o fecha.
# No usarlo en hojas con fórmulas o cifras que se suman o grafican.
function Write-Table($ws, [int]$row, [string[]]$headers, [object[]]$rows, [string[]]$props, [switch]$AsText) {
    $cols = $headers.Count
    $count = [Math]::Max($rows.Count, 0)
    $array = New-Object 'object[,]' ($count + 1), $cols
    for ($c = 0; $c -lt $cols; $c++) { $array[0, $c] = $headers[$c] }
    for ($r = 0; $r -lt $count; $r++) {
        for ($c = 0; $c -lt $cols; $c++) {
            $value = $rows[$r].($props[$c])
            if ($value -is [System.Array]) { $value = ($value -join ', ') }
            $array[($r + 1), $c] = $value
        }
    }
    $range = $ws.Range($ws.Cells($row, 1), $ws.Cells($row + $count, $cols))
    if ($AsText) { $range.NumberFormat = '@' }
    $range.Value2 = $array
    $head = $ws.Range($ws.Cells($row, 1), $ws.Cells($row, $cols))
    $head.Font.Bold = $true
    $head.Font.Color = $white
    $head.Interior.Color = $navy
    $head.VerticalAlignment = -4108
    $range.Borders.LineStyle = 1
    $range.Borders.Color = $line
    $range.VerticalAlignment = -4160
    # La coma evita que PowerShell convierta el rango en una lista de celdas al devolverlo.
    return , $range
}

function Set-Widths($ws, [int[]]$widths) {
    for ($i = 0; $i -lt $widths.Count; $i++) { $ws.Columns($i + 1).ColumnWidth = $widths[$i] }
}

function Add-StatusColors($range) {
    $styles = @(
        @('Aprobada', 0xEAF4E3, 0x4A7A1E), @('Cumple', 0xEAF4E3, 0x4A7A1E),
        @('Con observación', 0xD8F0FD, 0x00538A),
        @('Fallida', 0xE2E4FB, 0x1E26B3), @('No cumple', 0xE2E4FB, 0x1E26B3),
        @('No ejecutada', 0xF3EDE9, 0x55484A)
    )
    foreach ($s in $styles) {
        $fc = $range.FormatConditions.Add(1, 3, "=""$($s[0])""")
        $fc.Interior.Color = $s[1]
        $fc.Font.Color = $s[2]
        $fc.Font.Bold = $true
    }
}

$excel = New-Object -ComObject Excel.Application
$excel.Visible = $false
$excel.DisplayAlerts = $false
# Formato en el idioma de Excel: un Excel en español leía el código inglés «0.0%» como «00%».
$pct = '0' + $excel.International(3) + '0%'
try {
    $wb = $excel.Workbooks.Add()
    $names = @('Resumen', 'Casos de prueba', 'Suites automatizadas', 'Rendimiento', 'Observaciones', 'Trazabilidad', 'Evidencias', 'Capturas')
    while ($wb.Worksheets.Count -lt $names.Count) { [void]$wb.Worksheets.Add([Type]::Missing, $wb.Worksheets.Item($wb.Worksheets.Count)) }
    for ($i = 0; $i -lt $names.Count; $i++) { $wb.Worksheets.Item($i + 1).Name = $names[$i] }
    foreach ($ws in $wb.Worksheets) { $ws.Cells.Font.Name = 'Arial'; $ws.Cells.Font.Size = 10 }

    # ------------------------------------------------------------ Casos de prueba
    $ws = $wb.Worksheets.Item('Casos de prueba')
    $headers = @('ID', 'Tipo', 'Caso', 'Requisito', 'Documento de origen', 'Ambiente', 'Pasos', 'Resultado esperado', 'Resultado obtenido', 'Estado', 'Evidencia', 'Fecha')
    $props = @('id', 'tipo', 'caso', 'requisito', 'origen', 'ambiente', 'pasos', 'esperado', 'obtenido', 'estado', 'evidencia', 'fecha')
    $range = Write-Table $ws 1 $headers $data.matrix $props -AsText
    Set-Widths $ws @(7, 12, 30, 20, 22, 12, 30, 30, 55, 15, 38, 11)
    $range.WrapText = $true
    $n = $data.matrix.Count
    Add-StatusColors ($ws.Range("J2:J$($n + 1)"))
    [void]$ws.Range("A1:L$($n + 1)").AutoFilter()
    $ws.Activate(); $excel.ActiveWindow.SplitRow = 1; $excel.ActiveWindow.SplitColumn = 1; $excel.ActiveWindow.FreezePanes = $true

    # ------------------------------------------------------------ Suites automatizadas
    $ws = $wb.Worksheets.Item('Suites automatizadas')
    $headers = @('ID', 'Suite', 'Comando', 'Total', 'Aprobadas', 'Fallidas', 'Omitidas', 'Duración (s)', 'Salida de consola', 'Reporte')
    $props = @('id', 'suite', 'comando', 'total', 'aprobadas', 'fallidas', 'omitidas', 'segundos', 'salida', 'reporte')
    $range = Write-Table $ws 1 $headers $data.suites $props
    $last = $data.suites.Count + 1
    $t = $last + 1
    $ws.Cells($t, 2).Value2 = 'Total'
    foreach ($col in @('D', 'E', 'F', 'G', 'H')) { $ws.Range("$col$t").Formula = "=SUM($($col)2:$col$last)" }
    $ws.Range("A$($t):J$t").Font.Bold = $true
    $ws.Cells($t + 1, 2).Value2 = 'Tasa de aprobación'
    $ws.Range("E$($t + 1)").Formula = "=IF(D$t=0,0,E$t/(D$t-G$t))"
    $ws.Range("E$($t + 1)").NumberFormatLocal = $pct
    $ws.Cells($t + 2, 2).Value2 = 'La tasa excluye las omitidas (8 xfail heredados de integración y pruebas live de Flutter que requieren manifiesto).'
    $ws.Cells($t + 2, 2).Font.Italic = $true
    $ws.Cells($t + 2, 2).Font.Color = $muted
    Set-Widths $ws @(7, 24, 60, 9, 11, 10, 10, 13, 30, 30)
    $range.WrapText = $true

    # ------------------------------------------------------------ Rendimiento
    $ws = $wb.Worksheets.Item('Rendimiento')
    $headers = @('ID', 'Escenario', 'Carga', 'Peticiones', 'Por segundo', 'Estados HTTP', 'p50 (ms)', 'p95 (ms)', 'Máx. (ms)', 'Resultado', 'Reporte')
    $props = @('id', 'escenario', 'carga', 'peticiones', 'porSegundo', 'estados', 'p50', 'p95', 'max', 'resultado', 'reporte')
    $range = Write-Table $ws 1 $headers $data.rendimiento $props
    $rows = $data.rendimiento.Count
    Set-Widths $ws @(7, 34, 28, 11, 11, 40, 10, 10, 10, 12, 44)
    $range.WrapText = $true
    Add-StatusColors ($ws.Range("J2:J$($rows + 1)"))
    $note = $rows + 3
    $ws.Cells($note, 1).Value2 = 'Ambiente: instalación local con Docker Desktop y servidor de desarrollo de un solo proceso (uvicorn --reload). Los tiempos son una línea base, no la capacidad de producción. Límites del servidor: 8 ingresos por correo y 20 por IP cada 5 minutos.'
    $ws.Cells($note, 1).Font.Italic = $true
    $ws.Cells($note, 1).Font.Color = $muted
    $chartRows = @()
    for ($r = 2; $r -le $rows + 1; $r++) { if ($ws.Cells($r, 7).Value2 -ne $null) { $chartRows += $r } }
    if ($chartRows.Count -gt 0) {
        $chartObj = $ws.ChartObjects().Add(20, ($note + 1) * 15 + 10, 760, 300)
        $chart = $chartObj.Chart
        $chart.ChartType = 57   # barras agrupadas horizontales
        # Las filas con tiempos son contiguas (la de tiempo real, sin tiempos, va al final).
        $first = ($chartRows | Measure-Object -Minimum).Minimum
        $lastRow = ($chartRows | Measure-Object -Maximum).Maximum
        # Etiquetas en una columna auxiliar oculta: dos filas de V-06 comparten escenario y se distinguen por la carga.
        for ($r = $first; $r -le $lastRow; $r++) {
            $name = $ws.Cells($r, 2).Text
            $repeated = @($data.rendimiento | Where-Object { $_.escenario -eq $name }).Count -gt 1
            $ws.Cells($r, 13).Value2 = $(if ($repeated) { "$name, $($ws.Cells($r, 3).Text)" } else { $name })
        }
        $ws.Columns(13).Hidden = $true
        $chart.PlotVisibleOnly = $false
        $labels = "M$($first):M$lastRow"
        $p50 = "G$($first):G$lastRow"
        $p95 = "H$($first):H$lastRow"
        $s1 = $chart.SeriesCollection().NewSeries(); $s1.Name = 'p50 (ms)'; $s1.Values = $ws.Range($p50); $s1.XValues = $ws.Range($labels)
        $s2 = $chart.SeriesCollection().NewSeries(); $s2.Name = 'p95 (ms)'; $s2.Values = $ws.Range($p95); $s2.XValues = $ws.Range($labels)
        $chart.HasTitle = $true
        $chart.ChartTitle.Text = 'Tiempo de respuesta por escenario (ms)'
        # Mismo orden que la tabla (las barras se dibujan de abajo hacia arriba) y eje de valores abajo.
        $chart.Axes(1).ReversePlotOrder = $true
        $chart.Axes(1).Crosses = 2
        $s1.Format.Fill.ForeColor.RGB = 0xD6622A
        $s2.Format.Fill.ForeColor.RGB = 0x4A3224
    }

    # ------------------------------------------------------------ Observaciones
    $ws = $wb.Worksheets.Item('Observaciones')
    $headers = @('ID', 'Severidad', 'Tipo', 'Descripción', 'Evidencia', 'Recomendación', 'Estado')
    $props = @('id', 'severidad', 'tipo', 'descripcion', 'evidencia', 'recomendacion', 'estado')
    $range = Write-Table $ws 1 $headers $data.observaciones $props -AsText
    Set-Widths $ws @(9, 12, 22, 70, 38, 45, 11)
    $range.WrapText = $true

    # ------------------------------------------------------------ Trazabilidad (estado por fórmula desde la matriz)
    $ws = $wb.Worksheets.Item('Trazabilidad')
    $headers = @('Documento de origen', 'Requisito', 'Caso', 'Estado del caso')
    $props = @('documento', 'requisito', 'caso', 'estado')
    $range = Write-Table $ws 1 $headers $data.trazabilidad $props
    $tr = $data.trazabilidad.Count
    $ws.Range("D2:D$($tr + 1)").Formula = "=IFERROR(INDEX('Casos de prueba'!`$J:`$J,MATCH(C2,'Casos de prueba'!`$A:`$A,0)),""Sin caso"")"
    Add-StatusColors ($ws.Range("D2:D$($tr + 1)"))
    Set-Widths $ws @(44, 42, 9, 18)
    $range.WrapText = $true
    [void]$ws.Range("A1:D$($tr + 1)").AutoFilter()

    # ------------------------------------------------------------ Evidencias (índice con enlaces relativos)
    $ws = $wb.Worksheets.Item('Evidencias')
    $desc = @{}
    foreach ($a in $data.archivos) { $desc[$a.archivo] = $a.descripcion }
    foreach ($cap in $data.capturas) { $desc[$cap.archivo] = "$($cap.origen): $($cap.descripcion)" }
    $files = @()
    $docs = @(
        @('reporte-evidencia.html', 'Reporte navegable', 'Resultados, salidas de consola, trazabilidad y capturas de la ronda'),
        @('evidencia-datos.json', 'Datos consolidados', 'Datos de los que salen este libro y el reporte navegable')
    )
    foreach ($doc in $docs) {
        $p = Join-Path $Folder $doc[0]
        if (Test-Path $p) { $files += [pscustomobject]@{ n = $files.Count + 1; archivo = $doc[0]; tipo = $doc[1]; descripcion = $doc[2]; kb = [Math]::Round((Get-Item $p).Length / 1KB, 1) } }
    }
    foreach ($sub in @('capturas', 'salidas', 'reportes')) {
        $dir = Join-Path $Folder $sub
        if (Test-Path $dir) {
            Get-ChildItem $dir -File | Sort-Object Name | ForEach-Object {
                $kind = @{ 'capturas' = 'Captura de pantalla'; 'salidas' = 'Salida de consola'; 'reportes' = 'Reporte de máquina' }[$sub]
                $files += [pscustomobject]@{ n = $files.Count + 1; archivo = "$sub/$($_.Name)"; tipo = $kind; descripcion = $desc["$sub/$($_.Name)"]; kb = [Math]::Round($_.Length / 1KB, 1) }
            }
        }
    }
    $range = Write-Table $ws 1 @('N°', 'Archivo', 'Tipo', 'Descripción', 'Tamaño (KB)') $files @('n', 'archivo', 'tipo', 'descripcion', 'kb')
    for ($r = 0; $r -lt $files.Count; $r++) {
        $cell = $ws.Cells($r + 2, 2)
        [void]$ws.Hyperlinks.Add($cell, $files[$r].archivo, [Type]::Missing, 'Abrir la evidencia', $files[$r].archivo)
    }
    Set-Widths $ws @(6, 44, 20, 72, 12)
    $range.WrapText = $true

    # ------------------------------------------------------------ Capturas (imágenes incrustadas, una por página impresa)
    $ws = $wb.Worksheets.Item('Capturas')
    $ws.Columns(1).ColumnWidth = 110
    $row = 1
    foreach ($cap in $data.capturas) {
        $path = Join-Path $Folder ($cap.archivo -replace '/', '\')
        if (-not (Test-Path $path)) { continue }
        if ($row -gt 1) { [void]$ws.HPageBreaks.Add($ws.Cells($row, 1)) }
        $ws.Cells($row, 1).Value2 = "$(Split-Path $path -Leaf) · $($cap.origen)"
        $ws.Cells($row, 1).Font.Bold = $true
        $ws.Cells($row, 1).Font.Color = $navy
        $ws.Cells($row + 1, 1).Value2 = "$($cap.descripcion). Casos: $($cap.casos)."
        $ws.Cells($row + 1, 1).WrapText = $true
        [void]$ws.Rows($row + 1).AutoFit()
        $pic = $ws.Shapes.AddPicture($path, 0, -1, 2, $ws.Cells($row + 2, 1).Top + 4, -1, -1)
        $pic.LockAspectRatio = -1
        if ($pic.Width -gt 560) { $pic.Width = 560 }
        if ($pic.Height -gt 400) { $pic.Height = 400 }
        $pic.Line.Visible = -1
        $pic.Line.ForeColor.RGB = $line
        $row = $row + 3 + [int][Math]::Ceiling(($pic.Height + 8) / $ws.StandardHeight)
    }

    # ------------------------------------------------------------ Resumen
    $ws = $wb.Worksheets.Item('Resumen')
    $ws.Cells(1, 1).Value2 = 'Informe de ejecución de pruebas: CoreStream App'
    $ws.Cells(1, 1).Font.Size = 16
    $ws.Cells(1, 1).Font.Bold = $true
    $ws.Cells(1, 1).Font.Color = $navy
    $info = @(
        @('Proyecto', 'CoreStream App, plataforma de Alloxentric (Capstone PTY4614)'),
        @('Equipo', $data.equipo),
        @('Fecha de ejecución', $data.resumen.fecha),
        @('Ambiente', 'Instalación local: Docker Desktop, API FastAPI multiempresa, PostgreSQL 15, Redis 7, Elasticsearch y Kibana 9.5.6, Mailpit'),
        @('Datos de prueba', 'Empresa dedicada pruebas-qa con 50 usuarios sintéticos; sin datos reales ni de la demostración'),
        @('Documento base', 'docs/plan-pruebas.md (diseño, trazabilidad y criterios)'),
        @('Herramientas', 'pytest, flutter test, ruff, mypy, scripts Node de humo, API en vivo, volumen y destructivas'),
        @('Documentos de la ronda', 'Este libro, su versión PDF, reporte-evidencia.html y las carpetas capturas, salidas y reportes')
    )
    for ($i = 0; $i -lt $info.Count; $i++) {
        $ws.Cells($i + 3, 1).Value2 = $info[$i][0]; $ws.Cells($i + 3, 1).Font.Bold = $true
        $ws.Cells($i + 3, 2).NumberFormat = '@'
        $ws.Cells($i + 3, 2).HorizontalAlignment = -4131
        $ws.Cells($i + 3, 2).Value2 = $info[$i][1]
    }
    $k = 12
    $ws.Cells($k, 1).Value2 = 'Resultado de los casos'; $ws.Cells($k, 1).Font.Bold = $true; $ws.Cells($k, 1).Font.Size = 12
    $kpi = Write-Table $ws ($k + 1) @('Estado', 'Casos', 'Porcentaje') @() @()
    $states = @('Aprobada', 'Con observación', 'Fallida', 'No ejecutada')
    for ($i = 0; $i -lt $states.Count; $i++) {
        $r = $k + 2 + $i
        $ws.Cells($r, 1).Value2 = $states[$i]
        $ws.Range("B$r").Formula = "=COUNTIF('Casos de prueba'!`$J:`$J,A$r)"
        $ws.Range("C$r").Formula = "=IF(`$B`$$($k + 6)=0,0,B$r/`$B`$$($k + 6))"
        $ws.Range("C$r").NumberFormatLocal = $pct
    }
    $tot = $k + 6
    $ws.Cells($tot, 1).Value2 = 'Total'
    $ws.Range("B$tot").Formula = "=SUM(B$($k + 2):B$($k + 5))"
    $ws.Range("C$tot").Formula = "=SUM(C$($k + 2):C$($k + 5))"
    $ws.Range("C$tot").NumberFormatLocal = $pct
    $ws.Range("A$($tot):C$tot").Font.Bold = $true
    $ws.Range("A$($k + 1):C$tot").Borders.LineStyle = 1
    $ws.Range("A$($k + 1):C$tot").Borders.Color = $line
    Add-StatusColors ($ws.Range("A$($k + 2):A$($k + 5)"))

    $b = $tot + 2
    $ws.Cells($b, 1).Value2 = 'Casos por tipo de prueba'; $ws.Cells($b, 1).Font.Bold = $true; $ws.Cells($b, 1).Font.Size = 12
    [void](Write-Table $ws ($b + 1) @('Tipo', 'Total', 'Aprobada', 'Con observación', 'Fallida', 'No ejecutada') @() @())
    $types = @('Humo', 'Automatizada', 'Funcional', 'Seguridad', 'Destructiva', 'Volumen', 'Manual')
    for ($i = 0; $i -lt $types.Count; $i++) {
        $r = $b + 2 + $i
        $ws.Cells($r, 1).Value2 = $types[$i]
        $ws.Range("B$r").Formula = "=COUNTIF('Casos de prueba'!`$B:`$B,A$r)"
        $cols = @('C', 'D', 'E', 'F')
        for ($j = 0; $j -lt 4; $j++) {
            $ws.Range("$($cols[$j])$r").Formula = "=COUNTIFS('Casos de prueba'!`$B:`$B,`$A$r,'Casos de prueba'!`$J:`$J,$($cols[$j])`$$($b + 1))"
        }
    }
    $endTypes = $b + 1 + $types.Count
    $ws.Range("A$($b + 1):F$endTypes").Borders.LineStyle = 1
    $ws.Range("A$($b + 1):F$endTypes").Borders.Color = $line

    $s = $endTypes + 2
    $ws.Cells($s, 1).Value2 = 'Pruebas automatizadas'; $ws.Cells($s, 1).Font.Bold = $true; $ws.Cells($s, 1).Font.Size = 12
    $suiteTotal = $data.suites.Count + 2
    $ws.Cells($s + 1, 1).Value2 = 'Pruebas ejecutadas'; $ws.Range("B$($s + 1)").Formula = "='Suites automatizadas'!D$suiteTotal"
    $ws.Cells($s + 2, 1).Value2 = 'Aprobadas'; $ws.Range("B$($s + 2)").Formula = "='Suites automatizadas'!E$suiteTotal"
    $ws.Cells($s + 3, 1).Value2 = 'Fallidas'; $ws.Range("B$($s + 3)").Formula = "='Suites automatizadas'!F$suiteTotal"
    $ws.Cells($s + 4, 1).Value2 = 'Tasa de aprobación'; $ws.Range("B$($s + 4)").Formula = "='Suites automatizadas'!E$($suiteTotal + 1)"
    $ws.Range("B$($s + 4)").NumberFormatLocal = $pct
    $ws.Cells($s + 5, 1).Value2 = 'Observaciones abiertas'; $ws.Range("B$($s + 5)").Formula = "=COUNTIF(Observaciones!`$G:`$G,""Abierta"")"
    $ws.Range("A$($s + 1):A$($s + 5)").Font.Bold = $true
    $ws.Range("A$($s + 1):B$($s + 5)").Borders.LineStyle = 1
    $ws.Range("A$($s + 1):B$($s + 5)").Borders.Color = $line

    $legend = $s + 7
    $ws.Cells($legend, 1).Value2 = 'Cómo leer este informe'; $ws.Cells($legend, 1).Font.Bold = $true
    $ws.Cells($legend + 1, 1).Value2 = 'Cada caso cita su evidencia (columna Evidencia): capturas, salidas de consola y reportes de máquina en las carpetas capturas, salidas y reportes junto a este archivo. Los totales se calculan con fórmulas sobre la hoja Casos de prueba.'
    $ws.Cells($legend + 2, 1).Value2 = 'Estados: Aprobada (cumple lo esperado), Con observación (cumple con un hallazgo registrado en Observaciones), Fallida, No ejecutada (fuera de esta ronda, con motivo).'
    $ws.Range("A$($legend + 1):F$($legend + 1)").Merge(); $ws.Range("A$($legend + 1)").WrapText = $true; $ws.Rows($legend + 1).RowHeight = 40
    $ws.Range("A$($legend + 2):F$($legend + 2)").Merge(); $ws.Range("A$($legend + 2)").WrapText = $true; $ws.Rows($legend + 2).RowHeight = 28
    Set-Widths $ws @(26, 16, 14, 16, 12, 14)
    $ws.Columns(2).ColumnWidth = 16
    $ws.Range("B3:B10").WrapText = $false
    $ws.Activate()
    $excel.ActiveWindow.DisplayGridlines = $false

    # Impresión y PDF: horizontal, pie con informe, hoja y página; encabezado de tabla repetido en cada página.
    $excel.PrintCommunication = $false
    foreach ($sheet in $wb.Worksheets) {
        $ps = $sheet.PageSetup
        $ps.Orientation = 2
        $ps.LeftMargin = $excel.InchesToPoints(0.4); $ps.RightMargin = $excel.InchesToPoints(0.4)
        $ps.TopMargin = $excel.InchesToPoints(0.5); $ps.BottomMargin = $excel.InchesToPoints(0.6)
        $ps.LeftFooter = "CoreStream App · Informe de pruebas $($data.resumen.fecha)"
        $ps.CenterFooter = '&A'
        $ps.RightFooter = 'Página &P de &N'
        if ($sheet.Name -eq 'Capturas') { $ps.Zoom = 100; continue }   # escala fija: respeta un salto de página por captura
        $ps.Zoom = $false
        $ps.FitToPagesWide = 1
        if ($sheet.Name -eq 'Resumen') { $ps.FitToPagesTall = 1; continue }   # el resumen cabe en una página
        $ps.FitToPagesTall = $false
        $ps.PrintTitleRows = '$1:$1'
    }
    $excel.PrintCommunication = $true
    # La matriz tiene 12 columnas: en A3 se lee sin lupa. Si la impresora predeterminada no ofrece A3, queda en A4.
    try { $wb.Worksheets.Item('Casos de prueba').PageSetup.PaperSize = 8 } catch { Write-Output 'Aviso: la matriz queda en A4 (la impresora predeterminada no ofrece A3).' }
    $wb.Worksheets.Item('Resumen').Activate()
    $excel.CalculateFull()
    if (Test-Path $output) { Remove-Item $output -Confirm:$false }
    $wb.SaveAs($output, 51)
    $pdf = [System.IO.Path]::ChangeExtension($output, '.pdf')
    if (Test-Path $pdf) { Remove-Item $pdf -Confirm:$false }
    $wb.ExportAsFixedFormat(0, $pdf)

    # Verificación: ninguna celda con error de fórmula.
    $errors = 0
    foreach ($sheet in $wb.Worksheets) {
        try { $bad = $sheet.UsedRange.SpecialCells(-4123, 16); $errors += $bad.Count } catch { }
    }
    $summary = $wb.Worksheets.Item('Resumen')
    $values = @()
    for ($r = 14; $r -le 18; $r++) { $values += "$($summary.Cells($r,1).Text)=$($summary.Cells($r,2).Text) ($($summary.Cells($r,3).Text))" }
    Write-Output ("Guardado: " + $output)
    Write-Output ("PDF: " + $pdf + " (" + [Math]::Round((Get-Item $pdf).Length / 1KB) + " KB)")
    Write-Output ("Celdas con error de fórmula: " + $errors)
    Write-Output ("Resumen: " + ($values -join ', '))
    $wb.Close($false)
} finally {
    $excel.Quit()
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
}
