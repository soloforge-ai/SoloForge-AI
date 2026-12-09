import 'dart:io';
import 'dart:typed_data';

import 'package:path_provider/path_provider.dart';
import 'package:video_player/video_player.dart';

Future<({VideoPlayerController controller, Future<void> Function() release})>
    openPromoPreview(Uint8List bytes) async {
  final directory = await (await getTemporaryDirectory()).createTemp('soloforge-promo-');
  Future<void> release() async {
    if (await directory.exists()) await directory.delete(recursive: true);
  }

  try {
    final file = File('${directory.path}/preview.mp4');
    await file.writeAsBytes(bytes, flush: true);
    return (controller: VideoPlayerController.file(file), release: release);
  } catch (_) {
    await release();
    rethrow;
  }
}
