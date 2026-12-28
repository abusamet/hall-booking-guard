# Automation workflow — daily hall diary audit

1. Export the booking diary to CSV each morning (columns in
   `examples/bookings.csv`).
2. Run the guard with your venue policy:

   ```bash
   python -m hall_booking_guard bookings.csv \
     --capacity "Gold Hall:500,Silver Hall:300" \
     --advance-min-pct 50 --catering-due-days 3 \
     --cancel-tiers "180:95,90:90,31:75,15:60,8:25,1:10,0:0" \
     --lang bn --strict --out report.txt
   ```

3. A non-zero exit means a critical finding (double booking, expired hold,
   balance due at the catering deadline, overdue balance, capacity
   overflow). Resolve those before taking new bookings for the same dates.
4. Review the client message drafts in the report, then send them yourself
   by phone/WhatsApp. The tool never sends anything.
5. Weekly: run with `--format csv` and archive the findings with the
   accounts book so refund and deposit decisions stay traceable.
