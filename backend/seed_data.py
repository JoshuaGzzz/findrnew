"""Demo catalog for FINDr: 60 realistic campus items (50 searchable, 6 pending drop-offs, 4 archived)
and 18 open missing-item reports across all 11 categories and 4 campus gates."""
from __future__ import annotations

WM = lambda f: f"https://commons.wikimedia.org/wiki/Special:FilePath/{f}?width=480"

DEFAULT_ACCOUNTS = [
    {"username": "staff", "password": "2026", "name": "Front Desk", "student_id": "STAFF-01", "role": "staff"},
    {"username": "guard2", "password": "2026", "name": "Guard Reyes", "student_id": "STAFF-02", "role": "staff"},
    {"username": "jamie", "password": "1234", "name": "Jamie Cruz", "student_id": "24-01234", "role": "student"},
    {"username": "ana", "password": "1234", "name": "Ana Reyes", "student_id": "24-00123", "role": "student"},
    {"username": "marco", "password": "1234", "name": "Marco Tan", "student_id": "24-02110", "role": "student"},
    {"username": "rafael", "password": "1234", "name": "Rafael Gomez", "student_id": "24-07410", "role": "student"},
    {"username": "trisha", "password": "1234", "name": "Trisha Mendoza", "student_id": "23-06615", "role": "student"},
]

# (title, category, gate, tags, description, age_days, age_hours, secret, photo_file, key_alias)
SEED_STAFF_ITEMS = [
    ("Black umbrella", "umbrellas", "g-lib", "black, folding", "Compact folding umbrella left on a reading table.", 3, 1, "wooden handle, initials MR written on the strap", "Umbrella.jpg", None),
    ("Black umbrella", "umbrellas", "g-eng", "black, long", "Long umbrella found beside the lockers.", 1, 3, "one broken rib, red tape wrapped around the handle", "Umbrella.jpg", None),
    ("Blue Hydro Flask tumbler", "bottles", "g-gym", "blue, steel, 32oz", "Insulated tumbler found at the bleachers.", 5, 0, "dent near the bottom, Naruto sticker on the side", "HydroFlask_Bottle.jpg", None),
    ("Black wallet", "wallets", "g-main", "black, leather", "Bifold wallet handed in by a student.", 2, 5, "student ID of a BSIT student, 200 pesos folded, photo of a cat", "A_men%27s_wallet.jpg", "wallet"),
    ("iPhone 13", "electronics", "g-lib", "midnight, cracked protector", "Phone found on a charging bench, screen locked.", 0, 6, "lock screen photo of a dog, cracked screen protector top left", "Apple_iPhone_13_Pro_on_MacBook_Pro_08.jpg", None),
    ("Grey backpack", "bags", "g-eng", "grey, nike", "Backpack left in the engineering lobby.", 12, 0, "small penguin keychain, yellow notebook and a calculator inside", "Backpack.jpg", None),
    ("Casio fx-991 calculator", "stationery", "g-lib", "scientific, black", "Scientific calculator found in a study room.", 35, 0, "initials JD scratched on the back", "Casio_fx-991EX_Scientific_Calculator.jpg", None),
    ("Black-framed eyeglasses", "accessories", "g-main", "glasses, black frame", "Eyeglasses in a soft case.", 41, 0, "left lens has a small scratch, blue cleaning cloth in the case", "Reading_glasses.jpg", None),
    ("House keys with red lanyard", "keys", "g-gym", "red, lanyard", "Three keys on a red lanyard.", 52, 0, "tiny bell attached, one key has green rubber cap", "Locally_made_keyholders.jpg", None),
    ("Student ID card", "ids", "g-main", "id, card", "Student ID card, name withheld for privacy.", 18, 0, "name on the card is Maria Santos", "Lanyard.JPG", None),
    ("AirPods case", "electronics", "g-lib", "white, earbuds", "White earbuds charging case.", 4, 0, "initials AB engraved on the lid", "AirPods.jpg", None),
    ("Maroon hoodie", "clothing", "g-gym", "maroon, hoodie", "Pullover hoodie, size M.", 8, 0, "inside tag has the name Reyes in marker", "MTV_hoodie.jpg", None),
    ("Sony wireless headphones", "electronics", "g-eng", "black, sony, over-ear", "Over-ear Bluetooth headphones in a zippered grey pouch.", 1, 8, "small Lo-Fi vinyl sticker inside the headband", "Headphones.jpg", None),
    ("Silver wristwatch", "accessories", "g-gym", "silver, analog, casio", "Brushed steel analog watch left near the locker benches.", 6, 4, "clasp engraved with 2024 graduation date", "Wristwatch.jpg", None),
    ("USB-C laptop charger", "electronics", "g-lib", "white, usb-c, 65w", "Braided 65W USB-C power brick found plugged under reading table 6.", 2, 2, "blue velcro cable tie with initials MT", "Charger.jpg", None),
    ("Anker 10000mAh power bank", "electronics", "g-main", "black, anker, portable", "Matte portable battery pack with short braided cord.", 9, 0, "scuff mark on LED corner and green tape on cable", "Power_bank.JPG", None),
    ("Stainless steel sports bottle", "bottles", "g-main", "silver, metal, 24oz", "Brushed steel water bottle with carabiner clip.", 14, 0, "campus varsity swim team decal near base", "Stainless_steel_water_bottle.jpg", None),
    ("Dotted engineering notebook", "stationery", "g-eng", "green, grid, a5", "Hardcover green A5 dotted notebook left in room 302.", 7, 0, "circuit diagrams and name Rivera on inside cover", "Notebook.jpg", None),
    ("Brown cardholder purse", "wallets", "g-lib", "brown, leather, slim", "Slim stitched leather card sleeve found by the photocopier.", 33, 0, "coffee punch card with 8 stamps and library pass", "Burberry_wallet.jpg", None),
    ("iPad Air tablet", "electronics", "g-lib", "silver, tablet, apple", "Tablet in a slate magnetic folio left on the 3rd-floor study carrel.", 0, 11, "astronaut wallpaper and pencil tip slightly worn", "Apple-iPad.JPG", "ipad"),
    ("MacBook Air 13-inch", "electronics", "g-eng", "silver, laptop, apple", "Laptop left in computer lab B after the 4 PM session.", 0, 9, "cat sticker next to trackpad and yellow rubber feet", "MacBook_with_Retina_Display.jpg", None),
    ("USB-C laptop charger", "electronics", "g-eng", "black, lenovo, 65w", "65W USB-C power adapter left beside lecture hall outlet.", 3, 6, "silver sharpie mark reading ENG-4B on brick", "Charger.jpg", None),
    ("Kingston 64GB flash drive", "electronics", "g-lib", "usb, silver, drive", "Metal thumb drive left plugged into print kiosk #2.", 1, 14, "red thread tied to keyring loop, thesis draft folder", "Kingston_USB_flash_drive.jpg", None),
    ("SanDisk 128GB USB drive", "electronics", "g-eng", "usb, black, red", "Retractable flash drive found on CAD lab workstation.", 16, 0, "initials KP carved on plastic slider", "USB_flash_drive.jpg", None),
    ("Logitech wireless mouse", "electronics", "g-lib", "grey, mouse, wireless", "Compact optical wireless mouse left near group study pods.", 4, 9, "missing battery cover latch, tiny star sticker underneath", "Computer_mouse-2005.jpg", None),
    ("Samsung Galaxy smartwatch", "accessories", "g-gym", "black, watch, sport", "Smartwatch with silicone strap found on the indoor track bench.", 2, 12, "blue silicone keeper loop and custom sunrise watchface", "Samsung_Smartwatch.jpg", None),
    ("Fitness tracker smartwatch", "accessories", "g-main", "black, smartwatch, strap", "Square-face digital watch found by the main walkway bench.", 11, 2, "small scratch across top bezel corner", "Smartwatch-828786.jpg", None),
    ("Aviator dark sunglasses", "accessories", "g-main", "sunglasses, dark, metal", "Polarized sunglasses left on a cafeteria table near Main Gate.", 5, 8, "bent right nose pad and microfiber pouch inside", "Sunglasses.jpg", None),
    ("Wire-frame reading spectacles", "accessories", "g-lib", "glasses, gold, thin", "Lightweight gold-rimmed eyeglasses left at periodicals counter.", 22, 0, "green hard shell case with optical receipt inside", "Full_Frame_Spectacles.jpg", None),
    ("Navy baseball cap", "clothing", "g-gym", "navy, cap, hat", "Cotton twill baseball cap left near the volleyball court.", 6, 10, "embroidered pine tree patch on the back strap", "Baseball_cap.jpg", None),
    ("Canvas gym duffel bag", "bags", "g-gym", "duffel, gym, dark", "Medium sports duffel bag left outside the shower lockers.", 3, 15, "contains jump rope, towel, and size 9 running shoes", "Duffel_bag_on_the_floor_next_to_a_chair_(9XiN0r2NWSM).jpg", None),
    ("Grey backpack", "bags", "g-gym", "grey, canvas, backpack", "Padded laptop backpack found on the upper bleachers.", 4, 3, "embroidered daisy pin on front pocket and purple water bottle sleeve", "Backpack.jpg", "pack2"),
    ("Tan leather shoulder handbag", "bags", "g-main", "tan, leather, purse", "Structured shoulder bag handed to the gate guard after dismissal.", 1, 20, "floral silk pouch and silver lip balm inside zipper pocket", "A_handbag.jpg", None),
    ("Cream cotton tote bag", "bags", "g-lib", "cream, tote, canvas", "Printed bookstore tote bag containing art sketch pads.", 10, 5, "enamel coffee cup pin clipped on left strap", "Tote_bag.jpg", None),
    ("Casio fx-991 calculator", "stationery", "g-eng", "scientific, grey, casio", "Engineering calculator found under desk in Hydraulics room.", 19, 0, "formula sheet taped inside slide cover, name Cruz", "Casio_Calculator.jpg", None),
    ("Zippered fabric pencil case", "stationery", "g-lib", "pouch, pens, stationery", "Canvas pouch packed with gel pens, correction tape, and highlighters.", 2, 18, "muji 0.38 black pen and wooden stamp inside", "Pencil_case.jpg", None),
    ("Organic Chemistry textbook", "stationery", "g-eng", "chemistry, book, hardcover", "Heavy hardcover science textbook left on corridor bench.", 13, 0, "sticky notes in chapter 9 and coffee ring on page 12", "Textbook.JPG", None),
    ("Stainless drafting steel ruler", "stationery", "g-eng", "ruler, metal, drafting", "30cm cork-backed stainless architecture ruler from studio 2B.", 27, 0, "blue masking tape wrapped around 15cm mark", "Steel_ruler_closeup.jpg", None),
    ("Parker silver ballpoint pen", "stationery", "g-main", "silver, pen, metal", "Refillable stainless steel ballpoint pen dropped near registrar window.", 31, 0, "engraved initials L.M. near clip", "Ballpoint_Pen.jpg", None),
    ("Spiral grid lab notebook", "stationery", "g-eng", "notebook, lab, spiral", "Wirebound lab logbook with physics experiment tables.", 38, 0, "polaroid photo tucked in back pocket", "Blank_Notebook.jpg", None),
    ("Vacuum insulated thermos flask", "bottles", "g-lib", "silver, thermos, hot", "Tall metal thermos flask with screw-cup lid found on 2nd floor.", 3, 9, "dent along rim and green frog decal", "Thermos.JPG", None),
    ("Matte steel insulated bottle", "bottles", "g-eng", "steel, bottle, 20oz", "Slim insulated canteen left outside electronics workshop.", 21, 0, "paracord handle braided in orange and black", "Stainless_steel_water_bottle.jpg", None),
    ("Student ID card", "ids", "g-lib", "id, lanyard, card", "University ID card in clear acrylic holder, name withheld.", 2, 1, "name on card is Gabriel Villanueva, BSCS", "Lanyard.JPG", None),
    ("Faculty library access pass", "ids", "g-main", "id, badge, access", "RFID building access badge on grey breakaway lanyard.", 15, 0, "sticker number 408 on back side", "Lanyard.JPG", None),
    ("Dorm padlock brass key", "keys", "g-main", "brass, key, dorm", "Single notched brass key dropped near jeepney waiting shed.", 44, 0, "stamped number 214B on key bow", "Standard-lock-key.jpg", None),
    ("Honda transponder car keys", "keys", "g-main", "car, fob, keys", "Black remote car key with two silver house keys attached.", 0, 16, "leather loop stamped with plate digits 482", "Car_keys.jpg", None),
    ("BMW remote key fob", "keys", "g-gym", "bmw, car, key", "Black key fob found in the gymnasium parking bay.", 36, 0, "scratched chrome trim and blue mini carabiner", "BMW_Car_Key.jpg", None),
    ("White vented bicycle helmet", "other", "g-main", "helmet, bike, cycling", "Lightweight road cycling helmet left by the North bike rack.", 8, 12, "reflective yellow tape strip on rear vent", "Bicycle_Helmet.JPG", None),
    ("Burgundy Littmann stethoscope", "other", "g-lib", "stethoscope, medical, nursing", "Nursing clinical stethoscope found in the quiet study wing.", 1, 5, "silver name tag reading RN-2026 on tubing", "STETHOSCOPE.jpg", None),
    ("Black clinical stethoscope", "other", "g-eng", "stethoscope, black, health", "Dual-head stethoscope left in multipurpose hall seating.", 47, 0, "spare grey ear tips inside zipper pouch", "Stethoscope_1.jpg", None),
]

# (title, category, gate, tags, description, age_days, disposition)
SEED_ARCHIVED_ITEMS = [
    ("Orange raincoat", "clothing", "g-main", "orange, raincoat", "Light foldable raincoat.", 70, "donated"),
    ("Canvas lab apron", "clothing", "g-eng", "white, lab, chemistry", "Cotton lab apron from the chemistry wing.", 64, "archived"),
    ("Faded blue gym jersey", "clothing", "g-gym", "blue, jersey, sports", "Intramurals mesh jersey left past retention.", 68, "donated"),
    ("Plastic exam clipboard", "stationery", "g-lib", "clipboard, brown, desk", "Hardboard clipboard held past 60 days.", 62, "archived"),
]

# (title, category, gate, tags, description, age_days, age_hours, secret, photo_file, finder_name, finder_id)
SEED_PENDING_ITEMS = [
    ("White earbuds", "electronics", "g-main", "white, wireless", "Found near the guard post. Left with the guard.", 0, 2, "tiny black scratch on the right bud", "AirPods.jpg", "Paolo Dizon", "24-00877"),
    ("Green tote bag", "bags", "g-lib", "green, canvas", "Canvas tote with books inside.", 0, 20, "a Hello Kitty keychain", "Tote_bag.jpg", "Lara Mendoza", "23-02210"),
    ("Blue notebook", "stationery", "g-eng", "blue, notebook", "Spiral notebook.", 3, 0, "name Jose on the first page", "Blank_Notebook.jpg", "Ken Villar", "22-01977"),
    ("Matte black wireless mouse", "electronics", "g-eng", "black, mouse, logitech", "Found on desk 12 of the robotics room.", 0, 5, "USB dongle stored inside battery compartment", "Computer_mouse-2005.jpg", "Dina Perez", "24-03318"),
    ("Pastel highlighter pouch", "stationery", "g-lib", "pastel, markers, case", "Clear mesh pouch with 6 pastel highlighters.", 0, 13, "mini sticky frog flags inside", "Pencil_case.jpg", "Nino Navarro", "25-00214"),
    ("Cycling helmet with strap", "other", "g-gym", "helmet, cycling, dark", "Found hooked to the gym railing after rain.", 1, 2, "small sticker of a lightning bolt on visor", "Bicycle_Helmet.JPG", "Carla Roque", "23-06102"),
]

# (owner_name, student_id, title, category, gate, tags, description, age_days, age_hours, contact)
SEED_MISSING_REPORTS = [
    ("Marco Tan", "24-02110", "MacBook 65W USB-C charger", "electronics", "g-lib", "white, usb-c, charger", "Left plugged into the floor socket under reading table 6.", 2, 6, "marco.tan@school.edu"),
    ("Sofia Lim", "23-04412", "Silver analog wristwatch", "accessories", "g-gym", "silver, watch, analog", "Took it off before varsity practice near the bleachers.", 6, 8, "sofia.lim@school.edu"),
    ("Enzo Rivera", "22-03109", "Calculus textbook and highlighter", "stationery", "g-eng", "calculus, book, yellow", "Stewart Calculus paperback with yellow sticky tabs in chapters 4-6.", 1, 5, "enzo.rivera@school.edu"),
    ("Bea Morales", "24-05188", "Honda key fob with leather loop", "keys", "g-main", "keys, honda, fob", "Black Honda key fob with two silver keys, dropped near the turnstile.", 0, 18, "bea.morales@school.edu"),
    ("Miguel Ocampo", "23-01844", "Navy denim jacket", "clothing", "g-lib", "navy, denim, jacket", "Medium wash denim jacket draped over a chair on the 2nd floor.", 4, 2, "miguel.ocampo@school.edu"),
    ("Hannah Sy", "25-00419", "Pastel Instax mini camera", "electronics", "g-gym", "camera, instax, pastel", "Mint-green instant film camera in a clear strap case after pep rally.", 2, 11, "hannah.sy@school.edu"),
    ("Rico Bautista", "22-07731", "Tortoiseshell reading glasses", "accessories", "g-eng", "glasses, brown, case", "Brown tortoiseshell frames in a tan magnetic snap case.", 5, 4, "rico.bautista@school.edu"),
    ("Camille Ong", "24-06201", "Burgundy nursing stethoscope", "other", "g-lib", "stethoscope, nursing, burgundy", "Left in the quiet study wing after anatomy review.", 1, 9, "camille.ong@school.edu"),
    ("Liam Aquino", "23-07190", "13-inch silver MacBook Air", "electronics", "g-eng", "macbook, laptop, silver", "Left in computer lab B right before the 5 PM dismissal.", 0, 12, "liam.aquino@school.edu"),
    ("Bianca Soriano", "24-08312", "Cream canvas sketchbook tote", "bags", "g-lib", "cream, tote, sketch", "Cotton tote carrying watercolor sketchbooks and brushes.", 10, 9, "bianca.soriano@school.edu"),
    ("Jules Castillo", "22-09014", "White road bicycle helmet", "other", "g-main", "helmet, bike, white", "Forgot it clipped near the North gate bicycle racks.", 8, 16, "jules.castillo@school.edu"),
    ("Nadine Flores", "25-01140", "Gold charm bracelet", "accessories", "g-main", "gold, bracelet, jewelry", "Thin gold chain bracelet with a tiny crescent moon charm.", 3, 12, "nadine.flores@school.edu"),
    ("Vince Alcantara", "23-05580", "64GB silver Kingston USB drive", "electronics", "g-lib", "usb, kingston, drive", "Contains capstone slides and CAD files; left at library printer.", 1, 18, "vince.alcantara@school.edu"),
    ("Tessa Yu", "24-04905", "BSCS student ID card", "ids", "g-lib", "id, card, lanyard", "Dropped somewhere between library stairs and study lounge.", 2, 4, "tessa.yu@school.edu"),
    ("Owen Ramos", "22-04122", "Matte black 32oz insulated bottle", "bottles", "g-gym", "black, bottle, gym", "Left courtside after PE volleyball scrimmage.", 4, 15, "owen.ramos@school.edu"),
    ("Chloe Velasquez", "25-02891", "Brown leather bifold coin purse", "wallets", "g-eng", "brown, wallet, purse", "Small zippered coin purse containing transit beep card.", 1, 10, "chloe.velasquez@school.edu"),
    ("Sean Pascual", "23-08840", "Black graphing calculator TI-84", "stationery", "g-eng", "calculator, ti84, black", "Left on a back-row armchair in lecture theater 104.", 6, 3, "sean.pascual@school.edu"),
]
