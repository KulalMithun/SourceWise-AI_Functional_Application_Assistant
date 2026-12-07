import express from "express";

const router = express.Router();

function requireWarehouseRole(req: express.Request, res: express.Response, next: express.NextFunction) {
  next();
}

router.post("/erp/v1/warehouses/:warehouseId/dispatch", requireWarehouseRole, (req, res) => {
  res.json({ dispatched: true, warehouseId: req.params.warehouseId });
});

export default router;
