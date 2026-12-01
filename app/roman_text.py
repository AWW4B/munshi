"""Roman Urdu for every sentence in the app map. check_map fails the build when one is missing."""

TEXT = {
    'Owner: sales, profit, drawer cash, debts, shop status; staff: own shift and sales':
        'Owner: sale, munafa, galla, udhaar aur dukan ka haal; staff: apni shift aur apni sale',
    'start selling':
        'sale shuru karein',
    'open Products':
        'Products kholein',
    'open Past sales':
        'Past sales kholein',
    'type or speak requests':
        'likh kar ya bol kar poochein',
    'hear the reply':
        'jawab sunein',
    'send':
        'bhej dein',
    'do the proposed change':
        'tajweez kiya hua kaam karein',
    'drop it':
        'rehne dein',
    'ask for approval':
        'ijazat maangein',
    'refresh access':
        'ijazat dobara check karein',
    'online server only':
        'sirf online server par',
    'choose reply language, listening and speaking':
        'jawab ki zaban, sunna aur bolna chunein',
    'get free listening, once':
        'muft sunne ka model ek baar download karein',
    'business approval, shops and bill, who may use the assistant':
        'business ki ijazat, dukanein aur bill, aur kaun assistant istemal kar sakta hai',
    'ask the platform to approve the business':
        'platform se business ki ijazat maangein',
    'let this person use the assistant':
        'is bande ko assistant dein',
    'take the assistant away':
        'assistant wapas le lein',
    'make a joining code':
        'dukan jorne ka code banayein',
    'join with a code':
        'code se judein',
    "stop a shop's assistant":
        'kisi dukan ka assistant band karein',
    'allow a shop':
        'dukan ko ijazat dein',
    'tap products, then charge':
        'cheezein dabayein, phir paise lein',
    'open payment':
        'payment kholein',
    'save the sale':
        'sale save karein',
    'nothing paid now':
        'abhi koi paise nahi diye',
    'split the payment':
        'payment ko hisson mein baantein',
    'set this cart aside':
        'yeh cart side par rakhein',
    'carts set aside':
        'side par rakhi carts',
    'bring a held cart back':
        'rakhi hui cart wapas layein',
    'drop a held cart':
        'rakhi hui cart hata dein',
    'drop a cart line':
        'cart se ek cheez hatayein',
    'reprint receipt':
        'raseed dobara print karein',
    'close':
        'band karein',
    'every receipt; click one to open it':
        'har raseed; kholne ke liye us par dabayein',
    'receive money against a balance':
        'baqaya ke paise wasool karein',
    'print it':
        'print karein',
    'goods back':
        'maal wapas',
    'save the return':
        'wapsi save karein',
    'stop':
        'rukein',
    'cancel the sale, stock returns':
        'sale cancel karein, stock wapas aa jayega',
    'later page':
        'agla safha',
    'earlier page':
        'pichhla safha',
    'catalogue, prices, stock':
        'cheezon ki list, qeematein aur stock',
    'new product':
        'naya product',
    'change a product':
        'product tabdeel karein',
    'move to recycle bin':
        'recycle bin mein daalein',
    'save':
        'save karein',
    'previous page':
        'pichhla safha',
    'next page':
        'agla safha',
    'stock counts and recent changes':
        'stock ki ginti aur haal ki tabdeeliyan',
    'correct a count':
        'ginti theek karein',
    'save the change':
        'tabdeeli save karein',
    'product groups':
        'cheezon ke group',
    'new category':
        'nayi category',
    'rename':
        'naam badlein',
    'what you asked suppliers for; stock changes only when received':
        'jo aap ne supplier se mangwaya; stock sirf maal aane par badalta hai',
    'new purchase order':
        'naya purchase order',
    'another product':
        'ek aur cheez',
    'goods arrived':
        'maal aa gaya',
    'save what arrived':
        'jo aaya hai usay save karein',
    'edit an open order':
        'khula order tabdeel karein',
    'stop waiting for it':
        'iska intezar band karein',
    'goods bought from suppliers':
        'supplier se khareeda hua maal',
    'add bought goods to stock':
        'khareeda maal stock mein daalein',
    'its products':
        'iski cheezein',
    'send goods back':
        'maal wapas bhejein',
    'who you buy from':
        'jin se aap khareedte hain',
    'new supplier':
        'naya supplier',
    'change':
        'tabdeel karein',
    'what you owe and payments':
        'aap par kitna baqaya hai aur payments',
    'save money paid':
        'diye hue paise save karein',
    'customers and what they owe':
        'gahak aur un ka udhaar',
    'new customer':
        'naya gahak',
    'udhaar history and payments':
        'udhaar ka hisaab aur payments',
    'save money received':
        'mile hue paise save karein',
    'money spent':
        'kharch hue paise',
    'record spending':
        'kharcha likhein',
    'replace a wrong entry':
        'ghalat entry badlein',
    'cancel with an opposite entry':
        'ulti entry se cancel karein',
    'your shift: starting cash, cash in and out, counting at close':
        'aap ki shift: shuru ke paise, paise aana jana, aakhir mein ginti',
    'start with counted cash':
        'gine hue paison se shuru karein',
    'cash put in, with reason':
        'galle mein dale paise, wajah ke saath',
    'cash removed, with reason':
        'galle se nikale paise, wajah ke saath',
    'count and finish':
        'ginein aur khatam karein',
    'money that came in without a sale':
        'sale ke ilawa aaya hua paisa',
    'record it':
        'usay likhein',
    'totals for a date range':
        'tareekhon ke darmiyan ka total',
    'revenue, cost, profit':
        'sale, lagat, munafa',
    'per day':
        'har din ka',
    'best sellers':
        'sab se zyada bikne wali cheezein',
    'who owes':
        'kis par udhaar hai',
    'spending':
        'kharchay',
    'money in and out, by method':
        'paisa aaya aur gaya, tareeqe ke hisaab se',
    'stock value':
        'stock ki qeemat',
    'your lists':
        'aap ki lists',
    'photos of old ledger books: check each line, then import into udhaar':
        'purani khata kitab ki tasveerein: har line check karein, phir udhaar mein daalein',
    'upload page photos':
        'safhon ki tasveerein daalein',
    'open a page':
        'safha kholein',
    'type another line':
        'ek aur line likhein',
    'keep your changes':
        'apni durustagi save karein',
    'change what customers owe':
        'gahakon ka baqaya tabdeel karein',
    'drop a line':
        'line hata dein',
    'list':
        'list',
    'connect your own WhatsApp Business account and see sent messages':
        'apna WhatsApp Business account jorein aur bheje hue message dekhein',
    'connect':
        'jorein',
    'remove the token':
        'token hata dein',
    'try a failed message again':
        'nakaam message dobara bhejein',
    'restock advice, sales forecast and margins from your records; nothing is ordered':
        'mangwane ka mashwara, sale ka andaza aur margin aap ke apne record se; kuch khud order nahi hota',
    'what to reorder and why':
        'kya aur kyun mangwana hai',
    'expected sales':
        'mutawaqqa sale',
    'low or below-cost products':
        'kam munafa ya lagat se neeche wali cheezein',
    'delivery days, spare stock, low margin':
        'delivery ke din, extra stock, kam margin',
    'earlier forecast against real sales':
        'pichhla andaza aur asal sale',
    'its delivery days':
        'is cheez ke delivery din',
    'shop name, currency, tax, receipt text':
        'dukan ka naam, currency, tax, raseed ki likhai',
    'staff sign-ins and roles':
        'staff ke sign-in aur role',
    'new sign-in':
        'naya sign-in',
    'role, password, switch off':
        'role, password, band karna',
    'save new user':
        'naya user save karein',
    'pair or remove phones':
        'phone jorein ya hatayein',
    'QR code for a phone':
        'phone ke liye QR code',
    'phone loses access':
        'phone ki rasai khatam',
    'refresh':
        'dobara check karein',
    'end the code':
        'code khatam karein',
    'shop name; businesses':
        'dukan ka naam; business',
    'rename the shop':
        'dukan ka naam badlein',
    'backups, restore, move to another computer':
        'backup, wapas lana, doosre computer par le jana',
    'save a copy now':
        'abhi copy save karein',
    'replace data with this copy':
        'data ko is copy se badlein',
    'whole shop in one file':
        'poori dukan ek file mein',
    'load such a file':
        'aisi file load karein',
    'sample data, empty shop only':
        'namoone ka data, sirf khaali dukan mein',
    'export as a spreadsheet':
        'spreadsheet ke taur par nikalein',
    'export':
        'nikalein',
    'your own lists and fields':
        'aap ki apni lists aur khaane',
    'new list':
        'nayi list',
    'get lists suggested from words':
        'bataane par lists ka mashwara lein',
    'ask for a suggestion':
        'mashwara maangein',
    'ask for changes':
        'tabdeeli maangein',
    'approve and make them':
        'manzoor karein aur banayein',
    'another field':
        'ek aur khaana',
    'add to the list':
        'list mein daalein',
    'archive field':
        'khaana archive karein',
    'archive the list':
        'list archive karein',
    'see records':
        'record dekhein',
    'archived records':
        'archive kiye hue record',
    'bring back':
        'wapas layein',
    'who changed what':
        'kis ne kya badla',
    'other POS databases (not usable in the desktop app yet)':
        'doosre POS database (desktop app mein abhi kaam nahi karta)',
    'add':
        'daalein',
    'check':
        'check karein',
    'its tables':
        'iske tables',
    'list tables':
        'tables ki list',
    'view':
        'dekhein',
    'allow a table':
        'table ki ijazat dein',
    'disallow':
        'ijazat khatam',
    'Pay a supplier':
        'Supplier ko paise dein',
    'Search the supplier.':
        'Supplier dhoondein.',
    'Press Ledger.':
        'Ledger dabayein.',
    'Type the amount.':
        'Raqam likhein.',
    'Press Pay supplier.':
        'Pay supplier dabayein.',
    'Return goods to a supplier':
        'Supplier ko maal wapas karein',
    'Open the purchase.':
        'Khareedari kholein.',
    'Type how many are going back.':
        'Likhein kitne wapas ja rahe hain.',
    'Press Return to supplier.':
        'Return to supplier dabayein.',
    'Cancel a purchase order':
        'Purchase order cancel karein',
    'Press Cancel order beside it and confirm.':
        'Us ke saath Cancel order dabayein aur confirm karein.',
    'Put cash in or take it out of the drawer':
        'Galle mein paise daalein ya nikalein',
    'Type why.':
        'Wajah likhein.',
    'Press Take cash out, or Add cash.':
        'Take cash out ya Add cash dabayein.',
    'Close your shift':
        'Apni shift band karein',
    'Count the drawer and type the amount.':
        'Galla ginein aur raqam likhein.',
    'Press Close shift and confirm.':
        'Close shift dabayein aur confirm karein.',
    'Open your shift':
        'Apni shift kholein',
    'Press Open shift.':
        'Open shift dabayein.',
    'Reverse other income':
        'Doosri aamdani ulti karein',
    'Press Reverse beside the entry and confirm.':
        'Entry ke saath Reverse dabayein aur confirm karein.',
    'Record other income':
        'Doosri aamdani likhein',
    'Press + Add income.':
        '+ Add income dabayein.',
    'Type where it came from.':
        'Likhein paisa kahan se aaya.',
    'Press Save.':
        'Save dabayein.',
    'Choose accepted payment methods':
        'Payment ke tareeqe chunein',
    'Tick the methods the shop accepts.':
        'Jo tareeqe dukan leti hai un par tick lagayein.',
    "Set a customer's credit limit":
        'Gahak ki udhaar had muqarrar karein',
    'Search the customer.':
        'Gahak dhoondein.',
    'Press Edit.':
        'Edit dabayein.',
    'Type the Credit limit (0 means none).':
        'Credit limit likhein (0 ka matlab koi had nahi).',
    'Give or remove the assistant':
        'Assistant dein ya hatayein',
    'In People in this shop, press Give (or Remove) beside the person.':
        'People in this shop mein bande ke saath Give (ya Remove) dabayein.',
    'Add a shop to the business':
        'Business mein ek dukan jorein',
    'Main shop: press Add another shop to get a code.':
        'Bari dukan: code lene ke liye Add another shop dabayein.',
    "On the other shop's computer open Home, Assistant access, type the code, press Join business.":
        'Doosri dukan ke computer par Home, Assistant access kholein, code likhein aur Join business dabayein.',
    'To stop a shop, press its On · switch off button.':
        'Dukan band karne ke liye us ka On · switch off button dabayein.',
    'Ask for assistant approval':
        'Assistant ki ijazat maangein',
    'Press Request access, then wait for approval.':
        'Request access dabayein, phir manzoori ka intezar karein.',
    'Change a password':
        'Password badlein',
    'Press Edit beside the person.':
        'Bande ke saath Edit dabayein.',
    'Type the new password.':
        'Naya password likhein.',
    'Switch off or change a staff sign-in':
        'Staff ka sign-in band ya tabdeel karein',
    'Choose the role, or untick Can sign in to switch them off.':
        'Role chunein, ya band karne ke liye Can sign in ka tick hatayein.',
    'Add a staff sign-in':
        'Staff ka sign-in banayein',
    'Press + Add user.':
        '+ Add user dabayein.',
    'Type a username.':
        'Username likhein.',
    'Choose the role.':
        'Role chunein.',
    'Type a password of 8 or more characters.':
        '8 ya zyada haroof ka password likhein.',
    'Press Create.':
        'Create dabayein.',
    'Pair a phone':
        'Phone jorein',
    'Choose who the phone acts as.':
        'Chunein ke phone kis ke naam par chalega.',
    'Press Show pairing code.':
        'Show pairing code dabayein.',
    'In the phone app press Scan the code on the computer. The code works once, for 3 minutes.':
        'Phone app mein Scan the code on the computer dabayein. Code ek baar, 3 minute ke liye chalta hai.',
    'Remove a phone':
        'Phone hatayein',
    'Press Remove beside the phone, then confirm.':
        'Phone ke saath Remove dabayein, phir confirm karein.',
    'Restore a backup':
        'Backup wapas layein',
    "Press Restore beside the copy you want and confirm. Today's data is saved first. Then restart the app.":
        'Jo copy chahiye us ke saath Restore dabayein aur confirm karein. Aaj ka data pehle save hota hai. Phir app dobara chalayein.',
    'Erase data':
        'Data mitayein',
    'The app has no erase button. Make a backup before any big change.':
        'App mein mitane ka button nahi. Koi bari tabdeeli karne se pehle backup banayein.',
    'Export records to a spreadsheet':
        'Record spreadsheet mein nikalein',
    'Under Export records press the kind you want; the file is saved on this computer.':
        'Export records mein jo chahiye us par dabayein; file isi computer par save hoti hai.',
    'Take a backup':
        'Backup lein',
    'Press Create backup now. Use download beside it to keep a copy elsewhere.':
        'Create backup now dabayein. Copy kahin aur rakhne ke liye us ke saath download dabayein.',
    'Move the shop to another computer':
        'Dukan doosre computer par le jayein',
    'Press Download package, copy the file to the new computer.':
        'Download package dabayein aur file naye computer par copy karein.',
    'On the new computer press Restore package and choose the file.':
        'Naye computer par Restore package dabayein aur file chunein.',
    'Load demo data':
        'Namoone ka data load karein',
    'Press Load demo data (shown only in an empty shop).':
        'Load demo data dabayein (sirf khaali dukan mein nazar aata hai).',
    'Cancel (void) a sale':
        'Sale cancel (void) karein',
    'Find the receipt.':
        'Raseed dhoondein.',
    'Click the sale.':
        'Sale par dabayein.',
    'Press Void sale and confirm. Stock goes back.':
        'Void sale dabayein aur confirm karein. Stock wapas aa jata hai.',
    'Return goods or refund':
        'Maal wapsi ya paise wapas',
    'Press Return items.':
        'Return items dabayein.',
    'Type how many came back.':
        'Likhein kitne wapas aaye.',
    'Press Record return and confirm.':
        'Record return dabayein aur confirm karein.',
    'Correct or reverse an expense':
        'Kharcha theek ya ulta karein',
    'Press Correct to replace it, or Reverse to cancel it.':
        'Badalne ke liye Correct, ya cancel karne ke liye Reverse dabayein.',
    'Press Save (or confirm).':
        'Save dabayein (ya confirm karein).',
    'Remove a product':
        'Product hatayein',
    'Press Edit beside the product.':
        'Product ke saath Edit dabayein.',
    'Press Archive and confirm. It can be restored from Recycle bin.':
        'Archive dabayein aur confirm karein. Recycle bin se wapas aa sakta hai.',
    'Remove a customer or supplier':
        'Gahak ya supplier hatayein',
    'Press Edit beside the person (suppliers are under Stock, Suppliers).':
        'Bande ke saath Edit dabayein (supplier Stock, Suppliers mein hain).',
    'Press Archive and confirm.':
        'Archive dabayein aur confirm karein.',
    'Bring back an archived record':
        'Archive kiya record wapas layein',
    'Press Restore beside the record.':
        'Record ke saath Restore dabayein.',
    'Archive a list or field':
        'List ya khaana archive karein',
    'Open the list in Lists.':
        'Lists mein woh list kholein.',
    'Use Archive beside a field, or Archive list.':
        'Khaane ke saath Archive dabayein, ya Archive list.',
    'Change shop name, currency, tax or receipt text':
        'Dukan ka naam, currency, tax ya raseed ki likhai badlein',
    'Edit the field (shop name, currency, tax, receipt text).':
        'Khaana tabdeel karein (dukan ka naam, currency, tax, raseed ki likhai).',
    'Press Save settings.':
        'Save settings dabayein.',
    'Hold a sale and resume it':
        'Sale side par rakhein aur wapas layein',
    'With products in the cart, press Hold sale.':
        'Cart mein cheezein hon to Hold sale dabayein.',
    'To bring it back, press Held sales, then Resume.':
        'Wapas lane ke liye Held sales dabayein, phir Resume.',
    'Take payment in two ways':
        'Do tareeqon se payment lein',
    'Press Charge.':
        'Charge dabayein.',
    'Press + Another method and enter each amount.':
        '+ Another method dabayein aur har raqam likhein.',
    'Press Complete sale.':
        'Complete sale dabayein.',
    'See money in and out':
        'Paisa aana jana dekhein',
    'Choose the dates.':
        'Tareekhein chunein.',
    'Press Cash flow.':
        'Cash flow dabayein.',
    'Receive an order':
        'Order wasool karein',
    'Press Receive beside the order.':
        'Order ke saath Receive dabayein.',
    'Enter what arrived and the invoice prices.':
        'Jo aaya aur bill ki qeematein likhein.',
    'Press Add to stock.':
        'Add to stock dabayein.',
    'Make a purchase order':
        'Purchase order banayein',
    'Press + New order.':
        '+ New order dabayein.',
    'Choose the supplier, then products and quantities.':
        'Supplier chunein, phir cheezein aur ginti.',
    'Press Save order.':
        'Save order dabayein.',
    'See what to reorder':
        'Dekhein kya mangwana hai',
    'Press Restock; each line shows why that quantity is suggested.':
        'Restock dabayein; har line batati hai itna kyun mangwana hai.',
    'See expected sales':
        'Mutawaqqa sale dekhein',
    'Press Forecast.':
        'Forecast dabayein.',
    'Find low or below-cost margins':
        'Kam ya lagat se neeche margin dhoondein',
    'Press Margins and choose the dates.':
        'Margins dabayein aur tareekhein chunein.',
    'Describe your records and get lists suggested':
        'Apni zaroorat bata kar lists ka mashwara lein',
    'Press Describe it to the assistant.':
        'Describe it to the assistant dabayein.',
    'Say what you want to keep.':
        'Batayein aap kya record rakhna chahte hain.',
    'Press Suggest lists, check it, then press Create these lists.':
        'Suggest lists dabayein, check karein, phir Create these lists dabayein.',
    'Import an old paper ledger':
        'Purana khata daalein',
    'Add a clear photo of a page.':
        'Safhe ki saaf tasveer daalein.',
    'Press Check, correct every line against the picture.':
        'Check dabayein aur har line tasveer se mila kar theek karein.',
    'Tick the lines you checked and press Import ticked entries.':
        'Check ki hui lines par tick lagayein aur Import ticked entries dabayein.',
    'Set up WhatsApp':
        'WhatsApp lagayein',
    'Follow the three steps, then paste the Phone number ID and token.':
        'Teen qadam poore karein, phir Phone number ID aur token daalein.',
    'Press Save WhatsApp setup.':
        'Save WhatsApp setup dabayein.',
    'Send on WhatsApp':
        'WhatsApp par bhejein',
    "Open the customer's Ledger.":
        'Gahak ka Ledger kholein.',
    'Press it, check the number, then Send message.':
        'Button dabayein, number check karein, phir Send message dabayein.',
    'Finish setting up the shop':
        'Dukan ka setup mukammal karein',
    'Setup opens from Home until it is finished. Press Help at the top of any screen for its tips.':
        'Setup poora hone tak Home se khulta hai. Kisi bhi screen ke tips ke liye upar Help dabayein.',
    'Add a category':
        'Category daalein',
    'Press + Add.':
        '+ Add dabayein.',
    'Type the name.':
        'Naam likhein.',
    'Give udhaar (credit sale)':
        'Udhaar par sale karein',
    'Tap the products.':
        'Cheezein dabayein.',
    'Choose the customer (needed for udhaar).':
        'Gahak chunein (udhaar ke liye zaroori hai).',
    'Press All on udhaar, or type the part paid and tick add the balance to udhaar.':
        'All on udhaar dabayein, ya jitne paise mile likhein aur baqi udhaar mein daalne par tick karein.',
    'Give a discount':
        'Riayat dein',
    'Type the discount on the whole sale; for one product use Off this line under it.':
        'Poori sale ki riayat likhein; ek cheez ke liye us ke neeche Off this line istemal karein.',
    'Receive udhaar money':
        'Udhaar ke paise wasool karein',
    'Press Receive payment.':
        'Receive payment dabayein.',
    'See who owes money':
        'Dekhein kis par udhaar hai',
    'Press Outstanding.':
        'Outstanding dabayein.',
    'Print or reprint a receipt':
        'Raseed print karein',
    'Press Print receipt.':
        'Print receipt dabayein.',
    'Make a sale':
        'Sale karein',
    'Search or scan the product.':
        'Cheez dhoondein ya scan karein.',
    'Tap it; change the quantity in the cart.':
        'Us par dabayein; cart mein ginti badlein.',
    'Check the amount paid and press Complete sale.':
        'Diye hue paise check karein aur Complete sale dabayein.',
    'Add a product':
        'Product daalein',
    'Fill name, cost price, sale price and opening stock.':
        'Naam, khareed qeemat, farokht qeemat aur shuru ka stock likhein.',
    'Change a price':
        'Qeemat badlein',
    'Search the product.':
        'Product dhoondein.',
    'Change Sale price.':
        'Sale price badlein.',
    'Correct stock':
        'Stock theek karein',
    'Press + Adjust stock.':
        '+ Adjust stock dabayein.',
    'Choose the product.':
        'Product chunein.',
    'Type + to add or - to remove, and a reason.':
        'Daalne ke liye + ya nikalne ke liye -, aur wajah likhein.',
    'Press Apply.':
        'Apply dabayein.',
    'Record a purchase':
        'Khareedari likhein',
    'Press + Record purchase.':
        '+ Record purchase dabayein.',
    'Choose product and supplier, enter quantity and unit cost.':
        'Product aur supplier chunein, ginti aur unit cost likhein.',
    'Add an expense':
        'Kharcha likhein',
    'Press + Add expense.':
        '+ Add expense dabayein.',
    'Type the category.':
        'Category likhein.',
    'Add a customer':
        'Gahak daalein',
    'Type name and phone.':
        'Naam aur phone number likhein.',
    'Add a supplier':
        'Supplier daalein',
    'See profit and sales totals':
        'Munafa aur sale ke total dekhein',
    'Press Summary.':
        'Summary dabayein.',
    'Create your own list':
        'Apni list banayein',
    'Press + Create a list.':
        '+ Create a list dabayein.',
    'Name it and add fields.':
        'List ka naam dein aur khaane daalein.',
    'Press Create list.':
        'Create list dabayein.',
    'Choose how the assistant listens and speaks':
        'Chunein assistant kaise sune aur bole',
    'Press Voice and choose for listening and for speaking.':
        'Voice dabayein aur sunne aur bolne ka tareeqa chunein.',
    'tips for this screen':
        'is screen ke tips',
    'point at each thing on this screen':
        'is screen ki har cheez dikhayein',
    'close the tip':
        'tip band karein',
    'leave setup for now':
        'setup abhi chhor dein',
    'save this setup step':
        'setup ka yeh qadam save karein',
    'no extra lists':
        'koi extra list nahi',
    'open Lists':
        'Lists kholein',
    'message the receipt':
        'raseed message karein',
    'remind them':
        'unhein yaad dilayein',
    'send their account':
        'un ka hisaab bhejein',
    'send the order to the supplier':
        'supplier ko order bhejein',
    'send it now':
        'abhi bhejein',
    'setup is complete':
        'setup mukammal hai',
    'talk to the assistant':
        'assistant se baat karein',
    'open or close the assistant':
        'assistant kholein ya band karein',
    'load again':
        'dobara load karein',
    'paid in full':
        'poori adaigi ho gayi',
    'partly paid; the rest is udhaar':
        'thori adaigi; baqi udhaar hai',
    'cancelled; stock went back':
        'cancel; stock wapas gaya',
    'goods that came back':
        'wapas aaya hua maal',
    'stock above minimum':
        'stock had se upar hai',
    'at or below minimum: reorder':
        'had par ya neeche: dobara mangwayein',
    'cancelled by an opposite entry':
        'ulti entry se cancel',
    'no longer has access':
        'ab rasai nahi',
    'assistant not approved or not given to you':
        'assistant manzoor nahi ya aap ko nahi diya',
    'asked, not decided':
        'manga gaya, faisla baqi',
    'online service unreachable; selling works':
        'online service tak rasai nahi; sale chalti rahegi',
    'owns the shop':
        'dukan ka malik',
    'manager account':
        'manager ka account',
    'cashier account':
        'cashier ka account',
    "today's sales incl. tax, less returns":
        'aaj ki sale tax samet, wapsi nikaal kar',
    'sales since the 1st, less returns':
        'pehli tareekh se sale, wapsi nikaal kar',
    'sales − tax − cost of goods, 30 days':
        'sale − tax − maal ki lagat, 30 din',
    'gross profit + other income − expenses, 30 days':
        'kul munafa + doosri aamdani − kharchay, 30 din',
    'your own sales incl. tax':
        'aap ki apni sale tax samet',
    "today's net profit":
        'aaj ka saaf munafa',
    'what all open shifts should hold':
        'tamam khuli shifts mein itne paise hone chahiyein',
    'starting cash plus your cash movements':
        'shuru ke paise aur aap ke galle ka aana jana',
    'udhaar not yet paid':
        'udhaar jo abhi nahi mila',
    'unpaid purchases':
        'ada na ki hui khareedari',
}
