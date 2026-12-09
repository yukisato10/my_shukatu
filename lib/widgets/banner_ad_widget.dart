import 'package:flutter/material.dart';

import '../ads/ad_telemetry.dart';
import 'managed_ad_view.dart';

class BannerAdWidget extends StatelessWidget {
  const BannerAdWidget({
    super.key,
    required this.adUnitId,
    this.enabled = true,
    this.placeholderHeight = 0,
    this.placement = AdPlacement.unspecified,
  });
  final String adUnitId;
  final bool enabled;
  final double placeholderHeight;
  final AdPlacement placement;
  @override
  Widget build(BuildContext context) => ManagedAdView(
    format: AdFormatKind.banner,
    placement: placement,
    adUnitId: adUnitId,
    enabled: enabled,
    placeholderHeight: placeholderHeight,
  );
}
