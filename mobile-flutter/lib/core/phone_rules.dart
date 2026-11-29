/// Même forme que le serveur (is_plausible_phone) : 6 à 15 chiffres, « + » initial admis.
bool isPlausiblePhone(String? value) {
  final text = (value ?? '').trim();
  if (!RegExp(r'^\+?[0-9(][0-9 ().-]*$').hasMatch(text)) return false;
  final digits = text.replaceAll(RegExp(r'[^0-9]'), '').length;
  return digits >= 6 && digits <= 15;
}
