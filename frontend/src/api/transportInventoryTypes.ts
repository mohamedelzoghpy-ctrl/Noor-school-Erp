export type Bus = {
  id: number;
  name: string;
  plate_no: string | null;
  capacity: number | null;
  driver_name: string | null;
  driver_phone: string | null;
  is_active: boolean;
};

export type RouteStop = {
  id: number;
  route_id: number;
  name: string;
  seq: number;
  pickup_time: string | null;
};

export type Route = {
  id: number;
  name: string;
  bus_id: number | null;
  bus_name: string | null;
  fee_amount: number;
  is_active: boolean;
  stops: RouteStop[];
};

export type TransportAssignment = {
  id: number;
  student_id: number;
  student_no: string;
  full_name: string;
  academic_year_id: number;
  route_id: number;
  route_name: string;
  stop_id: number | null;
  stop_name: string | null;
  created_at: string | null;
};

export type InventoryItem = {
  id: number;
  name: string;
  category: string;
  sku: string | null;
  unit: string;
  unit_price: number;
  stock_qty: number;
  reorder_level: number;
  is_active: boolean;
};

export type Movement = {
  id: number;
  item_id: number;
  item_name: string;
  movement_type: string;
  quantity: number;
  unit_price: number;
  reason: string | null;
  reference: string | null;
  student_id: number | null;
  student_no?: string | null;
  stock_qty: number;
  created_at: string | null;
};
