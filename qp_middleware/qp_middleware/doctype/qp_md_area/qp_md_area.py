# Copyright (c) 2026, Rafael Licett and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class qp_md_Area(Document):
	def validate(self):
		if self.area_name:
			self.area_name = " ".join(self.area_name.split())
