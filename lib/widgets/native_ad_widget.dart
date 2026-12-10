import 'dart:io';

import 'package:flutter/material.dart';

import '../ads/ad_telemetry.dart';
import '../config/ad_config.dart';
import 'managed_ad_view.dart';

class NativeAdWidget extends StatelessWidget {
  const NativeAdWidget({super.key});
  @override
  Widget build(BuildContext context) {
    if (!AdConfig.adsEnabled || !AdConfig.nativeEnabled || !Platform.isIOS) {
      return const SizedBox.shrink();
    }
    return ManagedAdView(
      format: AdFormatKind.native,
      placement: AdPlacement.news,
      adUnitId: AdConfig.nativeUnitId,
      placeholderHeight: 120,
    );
  }
}
