export type Role = "CLIENT" | "COUNTER" | "CONTROLLER" | "ADMIN";

export interface User {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
  role: Role;
  role_display: string;
  // Photo de profil (personnel), facultative.
  photo_url?: string;
  is_active?: boolean;
  // Mot de passe provisoire saisi par un administrateur : à remplacer avant tout le reste.
  must_change_password?: boolean;
  // E-mail confirmé par un code : seule condition pour « mot de passe oublié ».
  email_verified?: boolean;
  // Droits réglés par l'admin (agents seulement) : onglets de /admin ouverts, actions retirées.
  grants?: { tabs: string[]; actions_off: string[] };
}

export interface BoardingPoint {
  id: number;
  location: number;
  location_name?: string;
  name: string;
  active: boolean;
  order: number;
  map_url?: string;
  is_used?: boolean;
}

export interface Location {
  id: number;
  name: string;
  address: string;
  active: boolean;
  boarding_points?: BoardingPoint[];
}

export interface RouteStop {
  id: number;
  position: number;
  location_id?: number;
  name: string;
  offset_minutes?: number | null;
  boarding_points?: BoardingPoint[];
}

export interface Route {
  id: number;
  origin: number;
  destination: number;
  origin_detail: Location;
  destination_detail: Location;
  label: string;
  stops?: RouteStop[];
  active: boolean;
}

export interface Vehicle {
  id: number;
  category: "BUS" | "RENTAL";
  category_display: string;
  name: string;
  registration_number: string | null;
  capacity: number | null;
  controller_seats?: number;
  sellable_seats?: number | null;
  seat_configuration: Array<{ label: string; row?: number; column?: number }>;
  state: "ACTIVE" | "MAINTENANCE" | "UNAVAILABLE";
  state_display: string;
  base_location: number | null;
  base_location_detail?: Location;
  description: string;
  rental_daily_rate: string | null;
  driver_available: boolean;
  rental_daily_rate_with_driver?: string | null;
  driver_required?: boolean;
  brand?: string;
  model_name?: string;
  transmission?: "" | "MANUAL" | "AUTOMATIC";
  transmission_display?: string;
  fuel?: "" | "PETROL" | "DIESEL" | "HYBRID" | "ELECTRIC";
  fuel_display?: string;
  archived?: boolean;
  photo_url?: string;
  /** Faux si indisponible ou en maintenance : affiché « Indisponible », non demandable (calculé par le serveur). */
  rentable?: boolean;
}

export interface Fare {
  id: number;
  name: string;
  amount: string;
  currency: string;
}

export interface Trip {
  id: number;
  route: number;
  route_detail: Route;
  vehicle: number;
  vehicle_detail: Vehicle;
  departure_at: string;
  // Heure d'embarquement à l'origine, calculée par le serveur (départ − boarding_lead_minutes).
  boarding_at: string | null;
  arrival_at: string | null;
  status: string;
  status_display: string;
  note: string;
  available_seats: number;
  // Places réellement vendues ou retenues (les places de l'agence sans billet ne comptent pas).
  taken_seats?: number;
  current_fare: Fare | null;
  // Achat en ligne possible pour le trajet demandé, décidé par le serveur.
  online_sale?: { allowed: boolean; code: string | null; message: string; notice: string } | null;
}

export interface WeeklySchedule {
  id: number;
  day_of_week: number;
  day_of_week_display: string;
  route: number | null;
  route_detail: Route | null;
  vehicle: number | null;
  vehicle_detail: Vehicle | null;
  departure_time: string | null;
  departure_time_display: string | null;
  is_active: boolean;
  notes: string;
}

export interface Seat {
  id: number;
  trip: number;
  number: string;
  row: number | null;
  column: number | null;
  status: "AVAILABLE" | "HELD" | "PAID";
  status_display: string;
  // Place de devant encore libre, vendue seulement par l'agence (envoyé au personnel uniquement).
  agency_reserved?: boolean;
  hold_expires_at: string | null;
}

// Billet d'un voyage raté : ce que le serveur permet (absent sinon).
export interface ReportState { code: string; message: string; can_report: boolean; fee_fcfa: number; valid_until: string }

export interface Ticket {
  report_state?: ReportState | null;
  // Changement de date gratuit avant le départ (2 au plus) : décidé par le serveur.
  date_change?: { can_change: boolean; remaining: number; valid_until: string } | null;
  id: number;
  reference: string;
  print_info?: TicketPrintInfo;
  booking?: number | null;
  trip: number;
  trip_detail: Trip;
  origin?: number | null;
  destination?: number | null;
  origin_name?: string;
  destination_name?: string;
  origin_detail?: Location;
  destination_detail?: Location;
  boarding_point?: number | null;
  alighting_point?: number | null;
  boarding_point_name?: string;
  alighting_point_name?: string;
  boarding_display?: string;
  alighting_display?: string;
  segment_label?: string;
  departure_label?: string;
  effective_departure_at?: string;
  seat: number;
  seat_detail: Seat;
  seat_preference?: boolean;
  seat_summary_label?: string;
  passenger_name: string;
  passenger_phone: string;
  status: string;
  status_display: string;
  qr_token: string;
  // Lien public du billet ; vide tant que l'adresse du site n'est pas configurée.
  public_url?: string;
  channel: string;
  channel_display: string;
  reservation_expires_at: string | null;
  amount: string;
  currency: string;
  created_at: string;
  whatsapp_number?: string | null;
}

export interface BookingPassenger {
  id: number;
  full_name: string;
  phone: string;
  passenger_type: string;
  passenger_type_display: string;
}

export interface Booking {
  id: number;
  reference: string;
  trip: number;
  trip_detail: Trip;
  origin?: number | null;
  destination?: number | null;
  origin_name?: string;
  destination_name?: string;
  segment_label?: string;
  departure_label?: string;
  effective_departure_at?: string | null;
  contact_phone: string;
  status: "HELD" | "CONFIRMED" | "CANCELLED" | "EXPIRED" | "REFUND_DUE" | string;
  status_display: string;
  client_status_display?: string;
  reservation_expires_at: string | null;
  amount: string;
  currency: string;
  passengers: BookingPassenger[];
  tickets: Ticket[];
  payment_quotes: Array<{
    payment_method: number;
    label: string;
    amount: string | number;
    fee_amount: string | number;
    total: string | number;
    currency: string;
  }>;
  guest_access_token?: string;
  created_at: string;
}

export interface ParcelHistory {
  id: number;
  to_status: string;
  to_status_display: string;
  changed_at: string;
  changed_by_name: string;
}

export interface Parcel {
  id: number;
  tracking_number: string;
  kind?: "SHIPMENT" | "EXCESS_BAGGAGE";
  kind_display?: string;
  sender_name: string;
  sender_phone: string;
  recipient_name: string;
  recipient_phone: string;
  origin: number;
  destination: number;
  origin_detail: Location;
  destination_detail: Location;
  trip: number | null;
  description: string;
  paid?: boolean;
  photo_urls: string[];
  amount: string | null;
  weight_kg: string | null;
  status: string;
  status_display: string;
  pickup_recipient_identity: string;
  status_history: ParcelHistory[];
}

// Recherche de colis au guichet : état, action permise et départs possibles sont décidés par le serveur.
export interface DeskTrip { id: number; departure_at: string; label: string; bus: string }
export interface DeskParcel {
  id: number;
  tracking_number: string;
  origin: string;
  destination: string;
  sender_name: string;
  kind?: "SHIPMENT" | "EXCESS_BAGGAGE";
  kind_display?: string;
  sender_phone: string;
  recipient_name: string;
  recipient_phone: string;
  description: string;
  amount: number | null;
  paid: boolean;
  state: "waiting" | "loaded" | "road" | "arrived" | "delivered" | "cancelled";
  state_label: string;
  trip: DeskTrip | null;
  action: "load" | "arrive" | "deliver" | null;
  trips: DeskTrip[];
  history: Array<{ label: string; at: string; by: string }>;
}

export interface RentalBooking {
  id: number;
  reference: string;
  vehicle: number;
  vehicle_detail: Vehicle;
  starts_at: string;
  ends_at: string;
  with_driver: boolean;
  status: string;
  status_display: string;
  total_amount?: string | null;
  deposit_amount?: string | null;
  customer_detail?: User;
  created_at?: string;
  renter_full_name?: string;
  cip_number?: string;
  licence_number?: string;
  zone?: number | null;
  zone_name?: string;
}

export interface PaymentMethod {
  id: number;
  code: string;
  label: string;
  active: boolean;
  fee_percentage?: string | number;
  online?: boolean;
}

export interface ParcelTracking {
  tracking_number: string;
  origin: string;
  destination: string;
  current_step: string;
  photos?: string[];
  // Présent seulement quand le colis est chargé ou en route ; null sinon.
  bus?: { stops: string[]; departure_at: string; last_stop: string | null; last_confirmed_at: string | null } | null;
  steps: { key: string; label: string; done: boolean; current: boolean; reached_at: string | null }[];
}

export interface Contact {
  contact_phone: string;
  contact_whatsapp: string;
}

export interface Checkout {
  transaction_id: string;
  payment_url: string | null;
  simulated: boolean;
  payment_method: number;
  label: string;
  amount: string | number;
  fee_amount: string | number;
  total: string | number;
  currency: string;
}

export interface FeatureFlag {
  id: number;
  key: string;
  label: string;
  enabled: boolean;
  configuration: Record<string, unknown>;
}

export interface SegmentFare {
  id: number;
  label: string;
  start_name: string;
  end_name: string;
  amount: number;
  // Prix le jour du voyage (vide = prix de base) et réservation en ligne par sens.
  same_day_amount: number | null;
  online_forward: boolean;
  online_backward: boolean;
  currency: string;
  updated_at: string;
  updated_by_name: string;
  start_position: number;
  end_position: number;
  active: boolean;
}

export interface LineStopRow {
  location_id: number;
  name: string;
  position?: number;
  active?: boolean;
}

export interface LineState {
  stops: LineStopRow[];
  available: LineStopRow[];
  log: Array<{ id: number; created_at: string; detail: string; actor_name: string }>;
}

export interface BusPosition {
  id: number;
  route: string;
  stop: string;
  final: boolean;
  confirmed_at: string;
  confirmed_by: string;
}

export interface SegmentFareChange {
  id: number;
  created_at: string;
  label: string;
  old_amount: number | null;
  new_amount: number;
  note: string;
  changed_by_name: string;
}

export interface AgencyInfo {
  legal_name: string;
  ifu: string;
  rccm: string;
  capital: string;
  address: string;
  phones: string;
  email: string;
}

export interface AgencyProfile extends AgencyInfo {
  bank_accounts: string;
  updated_at: string;
  updated_by_name: string;
}

export interface Tax {
  id: number;
  name: string;
  rate: string;
  active: boolean;
  included: boolean;
  updated_at: string;
}

export interface AgencySettingChange {
  id: number;
  changed_at: string;
  kind: "AGENCY" | "TAX";
  kind_display: string;
  label: string;
  old_value: Record<string, unknown> | null;
  new_value: Record<string, unknown>;
  changed_by_name: string;
}

export interface NormalizedInvoiceBlock {
  code_mecef: string;
  nim: string;
  counters: string;
  date_time: string;
  qr_code: string;
  client_ifu: string;
  client_name: string;
}

export interface TicketPrintInfo {
  title: string;
  /** Téléphone du client, complet, fourni par le serveur ; vide si absent. */
  phone_display?: string;
  /** Facture normalisée DGI : présente seulement si la DGI l'a confirmée (jamais de faux code). */
  normalized_invoice?: NormalizedInvoiceBlock | null;
  paid: boolean;
  sale: string;
  payment_mode: string;
  boarding_place: string;
  origin?: string;
  destination?: string;
  boarding_point_name?: string;
  alighting_point_name?: string;
  boarding_display?: string;
  alighting_display?: string;
  segment_label?: string;
  departure_label?: string;
  departure_at?: string;
  is_offset?: boolean;
  price_incl_tax: number;
  price_excl_tax: number | null;
  tax_lines: Array<{ name: string; rate: string; amount: number }>;
  agency: AgencyInfo;
  conditions: string;
}

export interface ManualTicketChange {
  id: number;
  changed_at: string;
  reference: string;
  from_status: string;
  from_status_display: string;
  to_status: string;
  to_status_display: string;
  changed_by_name: string;
  note: string;
}

export interface PaymentIncident {
  id: number;
  created_at: string;
  source_display: string;
  event: string;
  external_id: string;
  amount: string | null;
  currency: string;
  amount_verified: boolean;
  booking_reference: string;
  reason: string;
  handled: boolean;
}

export interface SystemSetting {
  id: number;
  key: string;
  value: unknown;
  description: string;
}

export interface FareRule {
  id: number;
  route: number;
  route_detail: Route;
  name: string;
  rule_type: "STANDARD" | "ADVANCE" | "SAME_DAY" | "PROMOTION";
  rule_type_display: string;
  amount: string;
  currency: string;
  advance_days: number | null;
  active: boolean;
}

export interface TripBanner {
  banner_text: string;
  today_trips_count: number;
  has_departure_today: boolean;
}

export interface NextAvailable {
  trip_id: number;
  date: string;
  departure_at: string;
  formatted_date: string;
  formatted_time: string;
  route_label?: string;
}

export interface ParcelReceipt {
  /** Photos du colis : envoyées par le serveur seulement une fois payé. */
  photos?: string[];
  title: string;
  tracking_number: string;
  origin: string;
  destination: string;
  sender_name: string;
  sender_phone: string;
  recipient_name: string;
  recipient_phone: string;
  description: string;
  amount: number | null;
  currency: string;
  paid: boolean;
  payment_mode: string;
  paid_at: string | null;
  departure_at: string | null;
  created_at: string;
  status_display: string;
}

export interface SoldTicket {
  id: number;
  reference: string;
  route: string;
  departure_at: string;
  seat: string;
  passenger_name: string;
  passenger_phone: string;
  whatsapp_number?: string | null;
  amount_fcfa: number;
  status: string;
  status_display: string;
  sold_at: string;
  sold_by_name: string;
  // Moyen de paiement réellement encaissé (« Espèces », Mobile Money…).
  payment?: string;
  public_url: string;
  // Annulation d'une vente faite par erreur proposée (le serveur redécide).
  can_void?: boolean;
}
