// Descarga de un archivo generado por la app: solo en web; en Android no hay destino.
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'file_download_stub.dart' if (dart.library.js_interop) 'file_download_web.dart' as implementation;

/// Entrega [content] al navegador como archivo [filename]. Devuelve false si la
/// plataforma no puede descargar (Android/escritorio).
bool downloadTextFile(String filename, String content, {String mimeType = 'application/x-ndjson'}) =>
    implementation.downloadTextFile(filename, content, mimeType);

/// Igual que [downloadTextFile], para contenido binario (por ejemplo, un libro de Excel).
bool downloadBytesFile(String filename, List<int> content, {required String mimeType}) =>
    implementation.downloadBytesFile(filename, content, mimeType);

/// Si la plataforma puede entregar archivos (web). Proveedor para poder probar ambas variantes.
final fileDownloadSupportedProvider = Provider<bool>((_) => kIsWeb);
