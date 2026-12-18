import 'dart:js_interop';
import 'dart:typed_data';

import 'package:web/web.dart' as web;

bool downloadTextFile(String filename, String content, String mimeType) =>
    _download(filename, web.Blob([content.toJS].toJS, web.BlobPropertyBag(type: mimeType)));

bool downloadBytesFile(String filename, List<int> content, String mimeType) =>
    _download(filename, web.Blob([Uint8List.fromList(content).toJS].toJS, web.BlobPropertyBag(type: mimeType)));

bool _download(String filename, web.Blob blob) {
  final url = web.URL.createObjectURL(blob);
  final anchor = web.HTMLAnchorElement()
    ..href = url
    ..download = filename;
  web.document.body?.append(anchor);
  anchor.click();
  anchor.remove();
  web.URL.revokeObjectURL(url);
  return true;
}
